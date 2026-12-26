"""Compile guarded transition blocks against small, explicit C dispatch harnesses."""

from pathlib import Path

from smal import Machine
from smal.codegen.c import COptions, emit_statements, map_identifiers, map_types
from smal.core.interpreter import Configuration, Result, dispatch
from smal.core.semantics import lower

COUNTER = Path(__file__).parents[2] / "examples/counter"


def test_counter(compile_and_run) -> None:
    """Compare every counter configuration and input with reference dispatch."""
    machine = lower(Machine.from_file(COUNTER / "counter.smal"))
    names = map_identifiers(machine)
    types = map_types(machine, names)
    blocks = emit_statements(machine, names, types)
    assert blocks == emit_statements(machine, names, types)
    source = [
        '#include "counter.h"',
        "#include <assert.h>",
        "counter_step_t counter_dispatch(counter_t *machine, counter_event_t event) {",
        "switch (event) {",
    ]
    for transition, block in zip(machine.transitions, blocks, strict=True):
        assert "ERROR_RANGE" not in block
        source.extend([f"case {names.events[transition.event]}:", block, "break;"])
    source.extend(
        [
            "}",
            "return (counter_step_t){.result = COUNTER_REFUSED};",
            "}",
            "int main(void) {",
            "counter_t m = { .state = COUNTER_STATE_READY };",
            "counter_step_t step;",
        ]
    )
    for count in range(3):
        config = Configuration("Ready", (("count", count),))
        for event in machine.events:
            expected = dispatch(machine, config, event)
            source.extend(
                [
                    f"m.context.count = {count};",
                    f"step = counter_dispatch(&m, {names.events[event]});",
                    f"assert(step.result == {names.symbols[expected.result.name]});",
                    "assert(step.error == COUNTER_ERROR_NONE && m.state == COUNTER_STATE_READY);",
                    f"assert(m.context.count == {dict(expected.configuration.context)['count']});",
                    f"assert(step.effect_count == {len(expected.effects)});",
                ]
            )
            if expected.result is Result.ACCEPTED:
                value = expected.effects[0].args[0]
                source.extend(
                    [
                        "assert(step.effects[0].action == COUNTER_ACTION_DISPLAY);",
                        f"assert(step.effects[0].args.display.value == {value});",
                    ]
                )
    source.append("return 0; }")
    compile_and_run("\n".join(source), "-I", COUNTER)


SWAP = """
machine: Swap
initial: Start
final: [Done]
events: [go]
context:
  x: {type: int16, min: -2, max: 2, initial: 1}
  y: {type: int16, min: -2, max: 2, initial: 0}
  count: {type: uint8, initial: 0}
  enabled: {type: bool, initial: false}
actions:
  beep: {}
  report:
    params:
      - {name: switch, type: int8, min: -1, max: 1}
      - {name: other, type: int16}
      - {name: active, type: bool}
states:
  Start:
    transitions:
      - on: go
        target: Done
        update: {x: y, y: x, count: count + 1, enabled: not enabled}
        actions:
          - call: beep
          - {call: report, args: [x, y, enabled]}
  Done: {transitions: []}
"""


def test_staging_and_rollback(compile_and_run) -> None:
    """Force runtime checks, including a late failure after an effect was staged."""
    machine = lower(Machine.from_yaml(SWAP), search_limit=1)
    assert len(machine.warnings) == 2
    names = map_identifiers(machine, COptions(prefix="unit"))
    (block,) = emit_statements(machine, names, map_types(machine, names))
    source = (
        """
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
enum { UNIT_STATE_START, UNIT_STATE_DONE };
enum { UNIT_ACTION_BEEP, UNIT_ACTION_REPORT };
enum { UNIT_ACCEPTED, UNIT_ERROR };
enum { UNIT_ERROR_NONE, UNIT_ERROR_RANGE };
typedef struct {
    int state;
    struct { int16_t x, y; uint8_t count; bool enabled; } context;
} unit_t;
typedef struct {
    int result, error;
    uint8_t effect_count;
    struct {
        int action;
        union {
            struct { int8_t switch_2; int16_t other; bool active; } report;
        } args;
    } effects[2];
} unit_step_t;

static unit_step_t run(unit_t *machine) {
"""
        + block
        + """
}
int main(void) {
    unit_t m = { UNIT_STATE_START, { 1, -1, 254, false } };
    unit_step_t step = run(&m);
    assert(step.result == UNIT_ACCEPTED && step.error == UNIT_ERROR_NONE);
    assert(m.state == UNIT_STATE_DONE && m.context.x == -1 && m.context.y == 1);
    assert(m.context.count == 255 && m.context.enabled);
    assert(step.effect_count == 2 && step.effects[0].action == UNIT_ACTION_BEEP);
    assert(step.effects[1].action == UNIT_ACTION_REPORT);
    assert(step.effects[1].args.report.switch_2 == -1);
    assert(step.effects[1].args.report.other == 1 && step.effects[1].args.report.active);

    /* Both argument bounds and the uint8_t update bound can fail. */
    for (int i = 0; i < 3; ++i) {
        int16_t y = (int16_t)(i == 0 ? -2 : i == 1 ? 2 : 0);
        uint8_t count = (uint8_t)(i == 2 ? 255 : 0);
        m = (unit_t){ UNIT_STATE_START, { 1, y, count, false } };
        step = run(&m);
        assert(step.result == UNIT_ERROR && step.error == UNIT_ERROR_RANGE);
        assert(step.effect_count == 0 && m.state == UNIT_STATE_START);
        assert(m.context.x == 1 && m.context.y == y);
        assert(m.context.count == count && !m.context.enabled);
    }
    return 0;
}
"""
    )
    compile_and_run(source, "-I", COUNTER)


def test_disjoint_update_and_empty_effects() -> None:
    """Do not spell an unrepresentable destination bound for a disabled update."""
    machine = lower(
        Machine.from_yaml("""
machine: Disabled
initial: Ready
events: [tick]
context:
  x: {type: uint16, min: 500, initial: 500}
states:
  Ready:
    transitions:
      - {on: tick, guard: false, update: {x: 0}}
      - {on: tick, guard: else}
""")
    )
    names = map_identifiers(machine)
    disabled, fallback = emit_statements(machine, names, map_types(machine, names))
    assert "DISABLED_ERROR_RANGE" in disabled
    assert "effect_count" not in fallback
    assert "DISABLED_ACCEPTED" in fallback
