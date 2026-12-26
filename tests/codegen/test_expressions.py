"""C11 expression lowering, including differential execution against SMAL."""

import shutil
import subprocess
from pathlib import Path

import pytest

from smal import Machine
from smal.codegen.c import COptions, emit_expression, emit_literal, map_identifiers, map_types
from smal.core.interpreter import Configuration, Result, dispatch
from smal.core.semantics import lower

EXAMPLES = Path(__file__).parents[2] / "examples"


def test_counter_snapshots() -> None:
    """Read updates from the old context and effect arguments from the staged copy."""
    machine = lower(Machine.from_file(EXAMPLES / "counter/counter.smal"))
    names = map_identifiers(machine)
    types = map_types(machine, names)
    index = next(i for i, t in enumerate(machine.transitions) if t.event == "increment")
    transition = machine.transitions[index]
    plan = types.transitions[index]
    update = emit_expression(transition.updates[0][1], plan.updates["count"], names)
    assert update == "((uint32_t)(machine->context).count + (uint32_t)UINT8_C(1))"
    assert (
        emit_expression(transition.actions[0].args[0], plan.arguments[0][0], names, context="next")
        == "(next).count"
    )


def test_enum_and_fallback() -> None:
    """Use mapped enum names and negate the complete disjunction for fallbacks."""
    machine = lower(Machine.from_file(EXAMPLES / "traffic_light/traffic_light.smal"))
    names = map_identifiers(machine, COptions(prefix="led"))
    types = map_types(machine, names)
    guards = [
        emit_expression(t.guard, p.guard, names, context="ctx")
        for t, p in zip(machine.transitions, types.transitions, strict=True)
    ]
    condition = "((ctx).waiting && ((ctx).mode == LED_MODE_IDLE))"
    assert condition in guards
    assert f"(!{condition})" in guards
    assert "true" in guards


def test_reused_guard() -> None:
    """Keep repeated identical guard branches compact."""
    machine = lower(
        Machine.from_yaml("""
machine: Shared
initial: Ready
events: [tick]
context:
  switch: {type: bool, initial: true}
guards:
  a: switch and switch
  b: a or a
states:
  Ready:
    transitions: [{on: tick, guard: b and b}]
""")
    )
    names = map_identifiers(machine)
    plan = map_types(machine, names).transitions[0]
    assert (
        emit_expression(machine.transitions[0].guard, plan.guard, names)
        == "(machine->context).switch_2"
    )


@pytest.mark.parametrize(
    ("value", "ctype", "expected"),
    [
        (True, "bool", "true"),
        (False, "bool", "false"),
        (-127, "int8_t", "(-INT8_C(127))"),
        (-128, "int8_t", "INT8_MIN"),
        (-32768, "int16_t", "INT16_MIN"),
        (-(2**31), "int32_t", "INT32_MIN"),
        (-(2**63), "int64_t", "INT64_MIN"),
        (2**64 - 1, "uint64_t", "UINT64_C(18446744073709551615)"),
    ],
)
def test_literals(value, ctype, expected) -> None:
    """Keep the sign outside the integer macro and handle the signed minimum."""
    names = map_identifiers(lower(Machine.from_file(EXAMPLES / "counter/counter.smal")))
    assert emit_literal(value, ctype, names) == expected


def test_compiled_expressions(tmp_path: Path) -> None:
    """Compare actual compiled guards and action values at arithmetic boundaries."""
    compiler = shutil.which("cc") or shutil.which("gcc")
    if not compiler:
        pytest.skip("C11 compiler unavailable")
    source = [
        "#include <stdbool.h>",
        "#include <stdint.h>",
        "#include <assert.h>",
        "int main(void) {",
    ]
    cases = [
        ("uint8", "uint8", "x", "x >= 0", [0, 255]),
        ("uint8", "uint8", "x", "x == x", [0, 255]),
        ("uint8", "bool", "x < x", "x != 1", [0, 1, 255]),
        ("uint16", "uint32", "x * x", "x > 0", [0, 1, 65535]),
        ("uint32", "uint64", "x * x", "true", [0, 1, 2**32 - 1]),
        ("uint32", "int64", "x - 1", "true", [0, 1, 2**32 - 1]),
        ("int32", "int64", "-x", "true", [-(2**31), -1, 0, 2**31 - 1]),
        ("int8", "int32", "(x + 2) * (x - 3)", "not (x == 0 or x == 1)", range(-128, 128)),
        ("int64", "int64", "x", "x > -9223372036854775808 and x - 1 < 5", [-(2**63), -1, 6]),
        ("uint64", "uint64", "x", "x == 18446744073709551615 or x + 1 != 3", [2, 3, 2**64 - 1]),
        ("uint32", "bool", "x <= 2147483647", "x >= 1", [0, 1, 2**32 - 1]),
        ("int8", "int8", "2 - 2", "x != -3", [-3, 1]),
    ]
    for kind, output, expr, condition, values in cases:
        machine = lower(
            Machine.from_yaml(f"""
machine: Arithmetic
initial: Ready
events: [tick]
context:
  x: {{type: {kind}, initial: 0}}
actions:
  report:
    params: [{{name: value, type: {output}}}]
states:
  Ready:
    transitions:
      - on: tick
        guard: {condition}
        actions:
          - call: report
            args: ["{expr}"]
""")
        )
        names = map_identifiers(machine)
        types = map_types(machine, names)
        (transition,) = machine.transitions
        (plan,) = types.transitions
        guard = emit_expression(transition.guard, plan.guard, names, context="ctx")
        argument = emit_expression(
            transition.actions[0].args[0], plan.arguments[0][0], names, context="ctx"
        )
        source.append(f"{{ struct {{ {types.context['x']} x; }} ctx;")
        for x in values:
            step = dispatch(machine, Configuration("Ready", (("x", x),)), "tick")
            source.append(f"ctx.x = {emit_literal(x, types.context['x'], names)};")
            if step.result == Result.REFUSED:
                source.append(f"assert(!({guard}));")
            else:
                actual = step.effects[0].args[0]
                expected = emit_literal(actual, types.parameters["report"]["value"], names)
                source.extend([f"assert({guard});", f"assert(({argument}) == {expected});"])
        source.append("}")
    source.append("return 0; }")
    program = tmp_path / "expressions.c"
    program.write_text("\n".join(source) + "\n")
    executable = tmp_path / "expressions"
    subprocess.run(
        [
            compiler,
            "-std=c11",
            "-pedantic",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wconversion",
            "-Wsign-compare",
            str(program),
            "-o",
            str(executable),
        ],
        check=True,
    )
    subprocess.run([str(executable)], check=True)
