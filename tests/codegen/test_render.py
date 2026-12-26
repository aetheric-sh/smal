"""Run the example traces against independently compiled C translation units."""

from pathlib import Path

import pytest
from ruamel.yaml import YAML

from smal import Machine
from smal.codegen.c import CBackend, COptions, DispatchStrategy, build_model, emit_literal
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
