"""Semantic validation, normalization and finite-domain proofs."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from smal import Machine
from smal.core.diagnostics import Severity
from smal.core.semantics import SemanticError, lower

BASE = """machine: Test
initial: Ready
events: [tick]
context:
  x: {type: uint8, max: 3, initial: 0}
states:
  Ready:
    transitions:
      - on: tick
"""
EXAMPLES = Path(__file__).parents[2] / "examples"


def machine(extra: str = "") -> Machine:
    """Parse a single-state machine with optional extra YAML."""
    return Machine.from_yaml(BASE + extra + "\n", file="test.smal")


@pytest.mark.parametrize("name", ["turnstile", "traffic_light", "counter", "review"])
def test_reference_machines(name: str) -> None:
    """Repeated lowering produces identical immutable output."""
    path = EXAMPLES / name / f"{name}.smal"
    ir = lower(Machine.from_file(path))
    assert ir == lower(Machine.from_file(path))
    assert ir.transitions[0].span.start.file == str(path)
    assert not ir.warnings
    with pytest.raises(FrozenInstanceError):
        ir.transitions[0].event = "new"
    if name == "review":
        assert ir.final == ("Approved", "Rejected")


def test_constant_dependencies() -> None:
    """Evaluate forward references before narrowing the context."""
    ast = Machine.from_yaml(
        BASE.replace("max: 3", "max: CAP")
        + """
constants:
  CAP: {type: uint8, value: OFFSET * -2 + 1}
  OFFSET: {type: int8, value: -1}
  ENABLED: {type: bool, value: CAP != 4}
"""
    )
    ir = lower(ast)
    assert {c.name: c.initial for c in ir.constants} == {"OFFSET": -1, "CAP": 3, "ENABLED": True}
    domain = ir.context[0].domain
    assert (domain.minimum, domain.maximum, domain.representation) == (0, 3, "uint8")


@pytest.mark.parametrize("width", [8, 16, 32, 64])
@pytest.mark.parametrize("signed", [True, False])
def test_representation_limits(width: int, signed: bool) -> None:
    """Check both ends of each storage type without enumerating it."""
    kind = ("int" if signed else "uint") + str(width)
    limit = 1 << (width - int(signed))
    minimum = -limit if signed else 0
    template = BASE.replace("uint8, max: 3", kind)
    domain = lower(Machine.from_yaml(template)).context[0].domain
    assert (domain.minimum, domain.maximum) == (minimum, limit - 1)
    for value in [minimum - 1, limit]:
        with pytest.raises(SemanticError, match="SMAL2005"):
            lower(Machine.from_yaml(template.replace("initial: 0", f"initial: {value}")))


@pytest.mark.parametrize(
    ("extra", "code"),
    [
        ("guards: {tick: true}", 2001),
        ("guards: {bad: unknown}", 2002),
        ("guards: {bad: x + 1}", 2003),
        ("guards: {bad: bad}", 2004),
        ("guards: {a: b, b: a}", 2004),
        ("constants: {A: {type: int, value: B}, B: {type: int, value: A}}", 2004),
        ("constants: {A: {type: int, value: x}}", 2002),
        ("constants: {A: {type: uint8, value: 256}}", 2005),
        ("constants: {A: {type: enum, ref: x, value: 1}}", 2002),
        ("        guard: x == true", 2003),
        ("        guard: not x", 2003),
        ("        guard: x", 2003),
        ("        update: {x: false}", 2003),
        ("        update: {y: x}", 2002),
        ("        update: {x: G}\nguards: {G: true}", 2002),
        ("        update: {x: C}\nconstants: {C: {type: int, value: 3}}\nfinal: [Ready]", 2102),
        ("        target: Missing", 2101),
        ("final: [Other]", 2102),
        ("      - on: bad", 2101),
        ("      - on: tick", 2104),
        ("        guard: else", 2107),
        ("      - {on: tick, guard: else}", 2107),
        ("        guard: else\n      - {on: tick, guard: else}", 2107),
        ("        actions: [{call: log}]", 2201),
        ("        actions: [{call: log, args: [x]}]\nactions: {log: {}}", 2201),
        ("        update: {x: x + 1}", 2202),
        ("        update: {x: x - 1}", 2202),
        ("        update: {x: 4}", 2202),
    ],
)
def test_invalid_declarations(extra: str, code: int) -> None:
    """Reject malformed declarations, transitions and typed expressions."""
    with pytest.raises(SemanticError) as caught:
        lower(machine(extra))
    assert caught.value.diagnostic.code == f"SMAL{code}"
    assert caught.value.diagnostic.span.start.file == "test.smal"


@pytest.mark.parametrize(
    ("before", "after", "code"),
    [
        ("initial: Ready", "initial: Missing", 2101),
        ("max: 3", "max: 256", 2005),
        ("max: 3", "min: -1", 2005),
        ("max: 3", "min: 2, max: 1", 2005),
        ("max: 3", "max: missing", 2002),
        ("states:", "states:\n  Other: {transitions: [{on: tick}]}", 2103),
        ("states:", "states:\n  Other: {transitions: []}", 2102),
        ("states:", "final: [Other]\nstates:\n  Other: {transitions: [{on: tick}]}", 2102),
    ],
)
def test_invalid_graph_or_domain(before: str, after: str, code: int) -> None:
    """Check graph structure and bounds before transition lowering."""
    with pytest.raises(SemanticError, match=f"SMAL{code}"):
        lower(Machine.from_yaml(BASE.replace(before, after)))


def test_named_guards_and_fallback() -> None:
    """Normalize references and scope a reordered fallback to one event."""
    named = (
        BASE.replace("[tick]", "[tick, other]")
        + """        guard: else
      - {on: other}
      - {on: tick, guard: low}
      - {on: tick, guard: x > 2}
guards:
  low: small and x != 1
  small: x < 2
"""
    )
    ir = lower(Machine.from_yaml(named))
    assert ir == lower(Machine.from_yaml(named.replace("guard: low", "guard: x < 2 and x != 1")))
    assert ir.transitions[1].guard.definition is not None
    fallback = ir.transitions[-1].guard
    assert fallback.op == "not" and fallback.args[0].op == "or"


def test_overlap_witness() -> None:
    """Find a shared boundary even though it is unreachable from the initial value."""
    ast = machine("        guard: x <= 2\n      - {on: tick, guard: x >= 2}")
    with pytest.raises(SemanticError) as caught:
        lower(ast)
    diagnostic = caught.value.diagnostic
    assert diagnostic.code == "SMAL2105"
    assert "{'x': 2}" in diagnostic.message
    assert diagnostic.related[0].start.line < diagnostic.span.start.line
    with pytest.raises(SemanticError, match="SMAL2106"):
        lower(ast, search_limit=1)


def test_large_domain() -> None:
    """Prove disjoint guards and safe arithmetic over a full 64-bit domain."""
    ast = Machine.from_yaml(
        BASE.replace("uint8, max: 3", "uint64")
        + """
        guard: x < MAX
        update: {x: x + 1}
      - {on: tick, guard: x == MAX}
constants:
  MAX: {type: uint64, value: 18446744073709551615}
"""
    )
    assert not lower(ast).warnings


def test_range_budget() -> None:
    """Report unproven safety explicitly when the box limit is reached."""
    ast = machine("        guard: x < 3\n        update: {x: x + 1}")
    (warning,) = lower(ast, search_limit=1).warnings
    assert warning.severity == Severity.WARNING and warning.code == "SMAL2203"
    assert not lower(ast).warnings


def test_post_update_arguments() -> None:
    """Evaluate all assignments simultaneously before checking the argument."""
    text = (
        BASE.replace("context:", "context:\n  y: {type: int, min: 0, max: 3, initial: 1}")
        + """
        guard: x == 0 and y == 3
        update: {x: y, y: x}
        actions: [{call: report, args: [y]}]
actions:
  report:
    params: [{name: n, type: uint8, max: 0}]
"""
    )
    assert not lower(Machine.from_yaml(text)).warnings
    with pytest.raises(SemanticError, match="report.n"):
        lower(Machine.from_yaml(text.replace("args: [y]", "args: [x]")))
    with pytest.raises(SemanticError, match="Expected int"):
        lower(Machine.from_yaml(text.replace("args: [y]", "args: [true]")))


def test_enum_names_and_witness() -> None:
    """Check nominal enum typing and decode enum and Boolean witnesses."""
    text = (
        BASE.replace(
            "context:",
            """constants:
  OFF: {type: enum, ref: mode, value: idle}
context:
  mode: {type: enum, values: [idle, active], initial: OFF}
  phase: {type: enum, values: [start, end], initial: start}
  enabled: {type: bool, initial: true}""",
        )
        + """
        guard: enabled and mode == OFF
      - {on: tick, guard: mode != active}
"""
    )
    with pytest.raises(SemanticError, match=".*'enabled': True, 'mode': 'idle'"):
        lower(Machine.from_yaml(text))
    with pytest.raises(SemanticError, match="enum:mode"):
        lower(Machine.from_yaml(text.replace("mode != active", "mode != phase")))


def test_shared_guard_tree() -> None:
    """Resolve reused subtrees without adding runtime state."""
    ast = machine("""        guard: pair
      - {on: tick, guard: x >= 2}
guards:
  half: x < 2
  pair: half and half""")
    ir = lower(ast)
    assert len(ir.context) == 1
    assert len(ir.transitions) == 2


def test_deep_tree() -> None:
    """Report expression nesting errors without an interpreter traceback."""
    import sys

    ast = machine("        guard: x == " + " + ".join(["1"] * sys.getrecursionlimit()))
    with pytest.raises(SemanticError, match="SMAL2006"):
        lower(ast)


def test_exhaustive_overlap_oracle() -> None:
    """Compare interval overlap decisions against a small independent truth table."""
    from itertools import combinations, product

    predicates = {
        "x < y": lambda x, y: x < y,
        "x >= y": lambda x, y: x >= y,
        "x == y": lambda x, y: x == y,
        "x != y": lambda x, y: x != y,
        "x * y > 2": lambda x, y: x * y > 2,
        "x + y <= -1": lambda x, y: x + y <= -1,
        "not (x == 2 or y < 0)": lambda x, y: not (x == 2 or y < 0),
        "x - y > 0 and x < 0": lambda x, y: x - y > 0 and x < 0,
        "-x == y": lambda x, y: -x == y,
    }
    base = BASE.replace("uint8, max: 3", "int, min: -2, max: 2").replace(
        "context:", "context:\n  y: {type: int, min: -2, max: 2, initial: 0}"
    )
    for left, right in combinations(predicates, 2):
        overlap = any(
            predicates[left](x, y) and predicates[right](x, y)
            for x, y in product(range(-2, 3), repeat=2)
        )
        ast = Machine.from_yaml(
            base + f"        guard: {left}\n      - on: tick\n        guard: {right}"
        )
        if overlap:
            with pytest.raises(SemanticError, match="SMAL2105"):
                lower(ast)
        else:
            assert len(lower(ast).transitions) == 2
