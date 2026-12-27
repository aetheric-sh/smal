"""Run the example traces against independently compiled C translation units."""

from pathlib import Path

import pytest
from ruamel.yaml import YAML

from smal import Machine
from smal.codegen.c import CBackend, COptions, DispatchStrategy, build_model, emit_literal
from smal.codegen.renderer import template_environment
from smal.core.semantics import lower

EXAMPLES = Path(__file__).parents[2] / "examples"


def _render(tmp_path, machine, options):
    backend = CBackend(options)
    files = backend.generate(machine)
    assert files == backend.generate(machine)
    for file in files:
        assert file.content.endswith("\n") and "\r" not in file.content
        (tmp_path / file.path).write_text(file.content, encoding="utf-8")
    return tuple(file.path for file in files)


@pytest.mark.parametrize("stem", ["counter", "traffic_light", "review", "turnstile"])
@pytest.mark.parametrize("dispatch", DispatchStrategy)
def test_trace(tmp_path, compile_and_run, stem, dispatch):
    """Check each result, snapshot and ordered effect against the M0 fixtures."""
    folder = EXAMPLES / stem
    machine = lower(Machine.from_file(folder / f"{stem}.smal"))
    options = COptions(prefix="device" if stem == "review" else None, dispatch=dispatch)
    header, source = _render(tmp_path, machine, options)
    assert (header, source) == (Path(f"{stem}.h"), Path(f"{stem}.c"))
    model = build_model(machine, options)
    n = model.names
    lines = [
        f'#include "{header}"',
        "#include <assert.h>",
        "#include <stddef.h>",
        "int main(void) {",
        f"{n.machine_type} m;",
        f"{n.types['step']} step;",
        f"assert(!{n.functions['init']}(NULL));",
        f"assert({n.functions['init']}(&m));",
        f"assert(m.state == {model.initial_state});",
    ]
    for row in YAML(typ="safe").load(folder / "trace.yaml"):
        event = n.events[row["input"]]
        lines.extend(
            [
                f"step = {n.functions['dispatch']}(&m, {event});",
                f"assert(step.result == {n.symbols[row['result'].upper()]});",
                f"assert(step.error == {n.symbols['ERROR_NONE']});",
                f"assert(m.state == {n.states[row['state']]});",
                f"assert(step.effect_count == {len(row['effects'])});",
            ]
        )
        for key, value in row["context"].items():
            field = next(f for f in model.context if f.name == n.context_fields[key])
            literal = emit_literal(value, field.type, n)
            lines.append(f"assert(m.context.{field.name} == {literal});")
        for i, (name, *args) in enumerate(row["effects"]):
            effect = f"step.effects[{i}]"
            action = next(a for a in model.actions if a.tag == n.actions[name])
            lines.append(f"assert({effect}.action == {action.tag});")
            for param, value in zip(action.parameters, args, strict=True):
                literal = emit_literal(value, param.type, n)
                lines.append(f"assert({effect}.args.{action.field}.{param.name} == {literal});")
    lines.append("}")
    compile_and_run("\n".join(lines) + "\n", tmp_path / source)


@pytest.mark.parametrize("dispatch", DispatchStrategy)
def test_no_effects(tmp_path, compile_and_run, dispatch):
    """Separate unknown events, unused events and invalid configurations."""
    machine = lower(
        Machine.from_yaml("""
machine: Pulse
initial: Ready
events: [tick, unused]
context:
  x: {type: int, min: -2, max: 2, initial: 0}
states:
  Ready:
    transitions: [{on: tick}]
""")
    )
    _, source = _render(tmp_path, machine, COptions(dispatch=dispatch))
    compile_and_run(
        """
#include "pulse.h"
#include <assert.h>
#include <stddef.h>
int main(void) {
    pulse_t m;
    assert(pulse_init(&m));
    assert(pulse_dispatch(NULL, PULSE_EVENT_TICK).error == PULSE_ERROR_NULL_MACHINE);
    assert(pulse_dispatch(&m, PULSE_EVENT_TICK).result == PULSE_ACCEPTED);
    assert(pulse_dispatch(&m, PULSE_EVENT_UNUSED).result == PULSE_REFUSED);
    assert(pulse_dispatch(&m, (pulse_event_t)99).error == PULSE_ERROR_UNKNOWN_EVENT);
    assert(pulse_dispatch(&m, (pulse_event_t)-1).error == PULSE_ERROR_UNKNOWN_EVENT);
    assert(pulse_dispatch(&m, (pulse_event_t)2).error == PULSE_ERROR_UNKNOWN_EVENT);
    assert(m.state == PULSE_STATE_READY && m.context.x == 0);
    m.context.x = -3;
    assert(pulse_dispatch(&m, PULSE_EVENT_TICK).error == PULSE_ERROR_INVALID_CONFIGURATION);
    assert(m.context.x == -3);
    assert(pulse_init(&m));
    m.state = (pulse_state_t)-1;
    assert(pulse_dispatch(&m, PULSE_EVENT_TICK).error == PULSE_ERROR_INVALID_CONFIGURATION);
    m.state = (pulse_state_t)1;
    assert(pulse_dispatch(&m, PULSE_EVENT_TICK).error == PULSE_ERROR_INVALID_CONFIGURATION);
    assert(pulse_dispatch(&m, (pulse_event_t)2).error == PULSE_ERROR_UNKNOWN_EVENT);
    m.state = (pulse_state_t)99;
    assert(pulse_dispatch(&m, PULSE_EVENT_TICK).error == PULSE_ERROR_INVALID_CONFIGURATION);
}
""",
        tmp_path / source,
    )


def test_table_callbacks(tmp_path, compile_and_run):
    """Keep callbacks distinct across normalized events, and share identical effects."""
    machine = lower(
        Machine.from_yaml("""
machine: Cases
initial: Ready
events: [doIt, do_it]
context:
  x: {type: uint8, max: 1, initial: 0}
  y: {type: uint8, max: 1, initial: 1}
actions:
  show:
    params: [{name: n, type: uint8}]
states:
  Ready:
    transitions:
      - on: doIt
        guard: x == 0
        update: {x: y, y: x}
        actions: [{call: show, args: [y]}]
      - on: do_it
        guard: x == 1
        update: {x: 0, y: 1}
        actions: [{call: show, args: [y]}]
""")
    )
    options = COptions()
    model = build_model(machine, options)
    first, second = model.table.rows
    assert first.guard != second.guard and first.update != second.update
    assert first.effects == second.effects
    assert len(model.table.effects) == 1
    _, source = _render(tmp_path, machine, options)
    compile_and_run(
        f"""
#include "cases.h"
#include <assert.h>
int main(void) {{
    cases_t m;
    assert(cases_init(&m));
    assert(cases_dispatch(&m, {second.event}).result == CASES_REFUSED);
    cases_step_t step = cases_dispatch(&m, {first.event});
    assert(step.result == CASES_ACCEPTED && m.context.x == 1 && m.context.y == 0);
    assert(step.effects[0].args.show.n == 0);
    step = cases_dispatch(&m, {second.event});
    assert(step.result == CASES_ACCEPTED && m.context.x == 0 && m.context.y == 1);
    assert(step.effects[0].args.show.n == 1);
}}
""",
        tmp_path / source,
    )


def test_table_effect_chains(tmp_path, compile_and_run):
    """Reuse callbacks across slots without merging duplicate calls or different arguments."""
    machine = lower(
        Machine.from_yaml("""
machine: Chains
initial: Ready
events: [go, again, reverse, idle]
context:
  count: {type: uint8, initial: 0}
actions:
  show:
    params: [{name: value, type: uint8}]
  beep: {}
states:
  Ready:
    transitions:
      - on: go
        update: {count: 7}
        actions:
          - {call: show, args: [count]}
          - {call: beep}
          - {call: show, args: [1]}
          - {call: show, args: [count]}
      - on: again
        actions:
          - {call: show, args: [count]}
          - {call: beep}
          - {call: show, args: [1]}
          - {call: show, args: [count]}
      - on: reverse
        actions: [{call: beep}, {call: show, args: [count]}]
      - on: idle
""")
    )
    options = COptions()
    table = build_model(machine, options).table
    rows = {row.event: row for row in table.rows}
    assert len(table.effects) == 3
    go = rows["CHAINS_EVENT_GO"]
    assert go.effects == rows["CHAINS_EVENT_AGAIN"].effects
    assert len(go.effects) == 4
    current, beep, literal, repeated = go.effects
    assert current == repeated and current != literal
    assert rows["CHAINS_EVENT_REVERSE"].effects == (beep, current)
    assert rows["CHAINS_EVENT_IDLE"].effects == ()
    _, source = _render(tmp_path, machine, options)
    code = (tmp_path / source).read_text()
    assert "chains_effect_fn effects[CHAINS_MAX_EFFECTS];" in code
    assert code.count(".effects = {") == 3 and "_chain_" not in code
    compile_and_run(
        """
#include "chains.h"
#include <assert.h>
int main(void) {
    chains_t machine;
    assert(chains_init(&machine));
    chains_step_t step = chains_dispatch(&machine, CHAINS_EVENT_GO);
    assert(step.result == CHAINS_ACCEPTED && step.effect_count == 4);
    assert(step.effects[0].args.show.value == 7);
    assert(step.effects[1].action == CHAINS_ACTION_BEEP);
    assert(step.effects[2].args.show.value == 1);
    assert(step.effects[3].args.show.value == 7);
    step = chains_dispatch(&machine, CHAINS_EVENT_REVERSE);
    assert(step.effect_count == 2 && step.effects[0].action == CHAINS_ACTION_BEEP);
    assert(step.effects[1].args.show.value == 7);
    step = chains_dispatch(&machine, CHAINS_EVENT_IDLE);
    assert(step.result == CHAINS_ACCEPTED && step.effect_count == 0);
}
""",
        tmp_path / source,
    )


def test_callback_type_collisions(tmp_path, compile_and_run):
    """Enum types and callback implementations can compete with generated typedefs."""
    machine = lower(
        Machine.from_yaml("""
machine: Alias
initial: Ready
events: [fn]
context:
  transition: {type: enum, values: [idle, busy], initial: idle}
  show_args: {type: enum, values: [quiet, loud], initial: quiet}
actions:
  show:
    params: [{name: n, type: uint8}]
states:
  Ready:
    transitions:
      - on: fn
        guard: transition == idle
        update: {transition: busy}
        actions: [{call: show, args: [1]}]
""")
    )
    _, source = _render(tmp_path, machine, COptions())
    compile_and_run(
        """
#include "alias.h"
#include <assert.h>
int main(void) {
    alias_t machine;
    assert(alias_init(&machine));
    alias_step_t step = alias_dispatch(&machine, ALIAS_EVENT_FN);
    assert(step.effect_count == 1 && step.effects[0].args.show.n == 1);
}
""",
        tmp_path / source,
    )


def test_custom_template_composes_c_macros():
    """Import declarations without the backend's ambient template variables."""
    machine = lower(Machine.from_file(EXAMPLES / "counter/counter.smal"))
    model = build_model(machine, COptions(prefix="device"))
    template = template_environment("smal.codegen.c").from_string(
        """{% import "macros/declarations.j2" as decl %}
{% import "macros/machine.j2" as machine %}
{{ decl.enum(spec.enums[0]) }}
{{ machine.context(spec) }}
{{ machine.public_api(spec) }}"""
    )
    result = template.render(spec=model)
    assert f"}} {model.enums[0].name};" in result
    assert f"typedef struct {model.names.types['context']}" in result
    assert "device_dispatch(" in result
    header, _ = CBackend(COptions(prefix="device")).generate(machine)
    for fragment in result.split("\n\n"):
        assert fragment in header.content


def test_dispatch_templates_share_header_and_select_one_implementation():
    """Check strategy composition even when no C compiler is available."""
    machine = lower(Machine.from_file(EXAMPLES / "counter/counter.smal"))
    markers = {
        DispatchStrategy.SWITCH: "switch (machine->state)",
        DispatchStrategy.MATRIX: "handlers[machine->state][event]",
        DispatchStrategy.TABLE: "device_transitions[i]",
    }
    headers = set()
    for strategy in DispatchStrategy:
        backend = CBackend(COptions(prefix="device", dispatch=strategy))
        header, source = backend.generate(machine)
        headers.add(header.content)
        assert source.content.count("bool device_init(") == 1
        assert source.content.count("device_dispatch(") == 1
        for key, marker in markers.items():
            assert (marker in source.content) == (key == strategy)
    assert len(headers) == 1
