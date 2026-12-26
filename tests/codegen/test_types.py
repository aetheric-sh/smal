"""C storage and operation planning from validated machines."""

from pathlib import Path

import pytest

from smal import Machine
from smal.codegen.c import COptions, CTypeError, map_identifiers, map_types
from smal.core.semantics import lower

EXAMPLES = Path(__file__).parents[2] / "examples"
BASE = """machine: Test
initial: Ready
events: [tick]
context:
  x: {type: uint8, initial: 0}
states:
  Ready:
    transitions:
      - on: tick
"""


def plan(storage: str, guard: str):
    """Plan a transition with one integer variable."""
    source = BASE.replace("type: uint8", f"type: {storage}") + f"        guard: {guard}\n"
    return map_types(lower(Machine.from_yaml(source, file="test.smal")))


@pytest.mark.parametrize(
    ("lo", "hi", "expected"),
    [
        (0, 255, "uint8_t"),
        (0, 256, "uint16_t"),
        (0, 65536, "uint32_t"),
        (0, 2**32, "uint64_t"),
        (-128, 127, "int8_t"),
        (-129, 127, "int16_t"),
        (-1, 32768, "int32_t"),
        (-(2**63), 2**63 - 1, "int64_t"),
    ],
)
def test_inferred_width(lo: int, hi: int, expected: str) -> None:
    """Choose the smallest supported type covering both inclusive bounds."""
    assert plan(f"int, min: {lo}, max: {hi}", "true").context["x"] == expected


def test_explicit_widths_and_action_order() -> None:
    """Preserve narrow domains inside wider declarations and stage action reads."""
    ir = lower(Machine.from_file(EXAMPLES / "counter/counter.smal"))
    types = map_types(ir)
    assert types.constants == {"LIMIT": "uint8_t", "START": "uint8_t"}
    assert types.parameters["display"]["value"] == "uint8_t"
    assert types.context["count"] == "uint8_t"
    plans = {t.event: p for t, p in zip(ir.transitions, types.transitions, strict=True)}
    assert plans["increment"].updates["count"].limits == (1, 2)
    assert plans["decrement"].updates["count"].limits == (0, 1)
    assert plans["increment"].arguments[0][0].limits == (1, 2)
    assert plans["reset"].arguments[0][0].limits == (0, 0)
    assert plan("int64, min: 0, max: 1", "true").context["x"] == "int64_t"


def test_enum_and_boolean() -> None:
    """Use the mapped nominal enum name for every occurrence."""
    machine = lower(Machine.from_file(EXAMPLES / "traffic_light/traffic_light.smal"))
    types = map_types(machine, map_identifiers(machine, COptions(prefix="led")))
    assert types.context == {"waiting": "bool", "mode": "led_mode_t"}
    assert any(
        t.updates["mode"].result == "led_mode_t" for t in types.transitions if "mode" in t.updates
    )


@pytest.mark.parametrize(
    ("storage", "expression", "ctype", "limits"),
    [
        ("uint16", "x * x", "uint32_t", (0, 65535**2)),
        ("uint32", "x * x", "uint64_t", (0, (2**32 - 1) ** 2)),
        ("int32", "x * x", "int64_t", (-(2**31) * (2**31 - 1), 2**62)),
        ("uint32", "x - 1", "int64_t", (-1, 2**32 - 2)),
        ("int32", "-x", "int64_t", (-(2**31 - 1), 2**31)),
        ("uint32", "x + 1", "uint64_t", (1, 2**32)),
    ],
)
def test_intermediates(storage: str, expression: str, ctype: str, limits: tuple[int, int]) -> None:
    """Widen before the operation, including signed differences and negation."""
    guard = plan(storage, expression + " > 0").transitions[0].guard
    assert guard.result == "bool"
    operation = guard.args[0]
    assert operation.operand_type == operation.result == ctype
    assert operation.limits == limits


def test_mixed_comparison() -> None:
    """Compare signed and unsigned operands in a lossless common type."""
    guard = plan("uint32", "x > -1").transitions[0].guard
    assert guard.operand_type == "int64_t" and guard.result == "bool"
    assert guard.args[1].folded == -1
    minimum = plan("int64", "x == -9223372036854775808").transitions[0].guard.args[1]
    assert minimum.result == "int64_t" and minimum.folded == -(2**63)


@pytest.mark.parametrize(
    "guard",
    [
        "x < MAX",
        "MAX > x",
        "not (x >= MAX)",
        "x != MAX",
        "x <= MAX - 1",
    ],
)
def test_guarded_uint64(guard: str) -> None:
    """Only consider inputs that can reach an update."""
    source = (
        BASE.replace("uint8", "uint64")
        + f"""        guard: {guard}
        update: {{x: x + 1}}
constants:
  MAX: {{type: uint64, value: 18446744073709551615}}
"""
    )
    types = map_types(lower(Machine.from_yaml(source)))
    assert types.transitions[0].updates["x"].result == "uint64_t"


def test_short_circuit_bounds() -> None:
    """Narrow the right operand on exactly the path where it runs."""
    for guard in ["x > 0 and x - 1 >= 0", "x == 0 or x - 1 >= 0"]:
        types = plan("uint64", guard)
        assert types.transitions[0].guard.args[1].args[0].operand_type == "uint64_t"


@pytest.mark.parametrize(
    ("storage", "guard", "line"),
    [
        ("int, min: 0, max: 18446744073709551616", "true", 5),
        ("uint64", "x + 1 > 0", 10),
        ("uint64", "x > -1", 10),
        ("uint64", "(x * x) == 0", 10),
        ("int64", "-x > 0", 10),
    ],
)
def test_unsupported_ranges(storage: str, guard: str, line: int) -> None:
    """Fail at the original declaration or operation without silent truncation."""
    with pytest.raises(CTypeError) as caught:
        plan(storage, guard)
    diagnostic = caught.value.diagnostic
    assert diagnostic.code == "SMAL3001"
    assert diagnostic.span.start.file == "test.smal"
    assert diagnostic.span.start.line == line


def test_shared_guards_and_unknown_comparison_bounds() -> None:
    """Preserve nonconstant bounds and share type information for repeated subtrees."""
    source = (
        BASE
        + """        guard: both
guards:
  condition: x < x + 1
  pair: condition and condition
  both: pair and pair
"""
    )
    tree = map_types(lower(Machine.from_yaml(source))).transitions[0].guard
    assert tree.args[0].args[0] is tree.args[1].args[0]
    assert tree.args[0].args[0].args[0].limits == (0, 255)


def test_enum_reference_and_constant_storage() -> None:
    """Share enum types across declarations while inferring folded integer constants."""
    source = BASE.replace(
        "context:",
        """constants:
  CAP: {type: int, value: 255 + 1}
  IDLE: {type: enum, ref: mode, value: idle}
actions:
  report:
    params: [{name: state, type: enum, ref: mode}]
context:
  mode: {type: enum, values: [idle, active], initial: IDLE}""",
    )
    types = map_types(lower(Machine.from_yaml(source)))
    assert types.constants["CAP"] == "uint16_t"
    assert types.constants["IDLE"] == types.parameters["report"]["state"] == types.context["mode"]
