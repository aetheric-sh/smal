"""Expression parsing at the Machine validation boundary."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from smal import Machine
from smal.core.diagnostics import SourceLocation
from smal.core.expressions.nodes import Binary, BooleanLiteral, IntegerLiteral, Name

EXAMPLES = Path(__file__).parents[2] / "examples"
BASE = """machine: Example
initial: Ready
events: [tick]
states:
  Ready:
    transitions:
      - on: tick
"""
TRANSITION = ("states", "Ready", "transitions", 0)


def test_counter_expressions() -> None:
    """Index all four expression positions without changing serialized input."""
    machine = Machine.from_file(EXAMPLES / "counter/counter.smal")
    limit = machine.expression(("constants", "LIMIT", "value"))
    assert isinstance(limit, Binary) and limit.operator == "+"
    assert limit.left.name == "START"
    assert isinstance(machine.expression(("constants", "START", "value")), IntegerLiteral)
    guard = machine.expression((*TRANSITION, "guard"))
    assert guard.operator == "<"
    assert guard.right.name == "LIMIT"
    assert guard.span == machine.span((*TRANSITION, "guard"))
    assert machine.expression((*TRANSITION, "update", "count")).right.value == 1
    arg = machine.expression((*TRANSITION, "actions", 0, "args", 0))
    assert isinstance(arg, Name) and arg.name == "count"
    assert machine.model_dump()["constants"]["LIMIT"]["value"] == "START + 2"


def test_guard_forms() -> None:
    """Keep named and inline guards unresolved and skip fallback syntax."""
    machine = Machine.from_file(EXAMPLES / "traffic_light/traffic_light.smal")
    assert machine.expression(("guards", "crossing_idle")).operator == "=="
    red = ("states", "Red", "transitions")
    assert machine.expression((*red, 1, "guard")).right.name == "crossing_idle"
    assert machine.expression((*red, 2, "guard")) is None
    assert Machine.from_yaml(BASE).expression((*TRANSITION, "guard")) is None


def test_native_values() -> None:
    """Distinguish Boolean and signed integer inputs with and without source maps."""
    machine = Machine.from_yaml(BASE + "        guard: TRUE\n        update: {x: -2}")
    data = machine.model_dump(exclude_unset=True)
    for model in (machine, Machine.model_validate(data)):
        guard = model.expression((*TRANSITION, "guard"))
        assert isinstance(guard, BooleanLiteral) and guard.value is True
        update = model.expression((*TRANSITION, "update", "x"))
        assert isinstance(update, IntegerLiteral) and update.value == -2


@pytest.mark.parametrize("quote", ["'", '"'])
def test_quoted_columns(quote: str) -> None:
    """Skip opening quotes for decoded token locations."""
    machine = Machine.from_yaml(BASE + f"        guard: {quote}x < 3{quote}", file="test")
    tree = machine.expression((*TRANSITION, "guard"))
    assert tree.left.span.start == SourceLocation("test", 8, 17)
    assert tree.right.span.start.column == 21


def test_error_paths() -> None:
    """Aggregate syntax and lexical failures with exact nested field locations."""
    text = (
        BASE
        + """        guard: 'a / b'
        update: {x: x +}
        actions:
          - {call: log, args: [x, '()']}
constants:
  LIMIT: {type: int, value: 2 +}
guards:
  ready: 'not'
"""
    )
    with pytest.raises(ValidationError) as caught:
        Machine.from_yaml(text, file="m")
    errors = {e["loc"]: e["ctx"]["error"].diagnostic for e in caught.value.errors()}
    assert set(errors) == {
        ("constants", "LIMIT", "value"),
        ("guards", "ready"),
        (*TRANSITION, "guard"),
        (*TRANSITION, "update", "x"),
        (*TRANSITION, "actions", 0, "args", 1),
    }
    lexical = errors[(*TRANSITION, "guard")]
    assert lexical.code == "SMAL1101"
    assert lexical.span.start == SourceLocation("m", 8, 19)
    assert errors[(*TRANSITION, "update", "x")].code == "SMAL1102"


def test_transformed_yaml() -> None:
    """Use the scalar span when YAML transformations change offsets."""
    machine = Machine.from_yaml(BASE + "guards:\n  valid: >-\n    x and\n    y\n")
    assert machine.expression(("guards", "valid")).span == machine.span(("guards", "valid"))
    with pytest.raises(ValidationError) as caught:
        Machine.from_yaml(BASE + 'guards:\n  invalid: "x \\x2f y"', file="m")
    error = caught.value.errors()[0]["ctx"]["error"].diagnostic
    assert error.span.start == SourceLocation("m", 9, 12)
