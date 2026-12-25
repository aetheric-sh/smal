"""Structural validation through the public machine API."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from smal import Machine
from smal.core.diagnostics import SourceLocation
from smal.core.loader import LoadError, load

EXAMPLES = Path(__file__).parents[2] / "examples"
BASE = """machine: Example
initial: Ready
events: [tick]
states:
  Ready:
    transitions:
      - on: tick
"""


@pytest.mark.parametrize("name", ["turnstile", "counter", "traffic_light", "review"])
def test_reference_machine(name: str) -> None:
    """Keep authored data and source maps separate when serializing."""
    path = EXAMPLES / name / f"{name}.smal"
    machine = Machine.from_file(path)
    assert machine.model_dump(exclude_unset=True) == load(path).data
    assert machine.span().start.file == str(path)
    dumped = machine.model_dump()
    assert Machine.model_validate(dumped).model_dump() == dumped


def test_transition_locations() -> None:
    """Resolve both key and value locations, including indexed sequence entries."""
    machine = Machine.from_yaml(BASE, file="test.smal")
    transition = machine.states["Ready"].transitions[0]
    assert transition.on == "tick"
    assert transition.target is None
    assert transition.guard is True
    path = ("states", "Ready", "transitions", 0)
    assert machine.span((*path, "on"), key=True).start == SourceLocation("test.smal", 7, 9)
    assert machine.span((*path, "on")).start == SourceLocation("test.smal", 7, 13)
    assert machine.span((*path, "guard")) is None


def test_declarations() -> None:
    """Preserve symbolic references, expressions and positional parameters."""
    machine = Machine.from_yaml(
        BASE
        + """
constants:
  START: {type: uint8, value: 0}
  ENABLED: {type: bool, value: true}
  IDLE: {type: enum, ref: mode, value: idle}
context:
  count: {type: int, min: START, max: 5, initial: START}
  mode: {type: enum, values: [idle, running], initial: IDLE}
  enabled: {type: bool, initial: ENABLED}
  offset: {type: int16, min: -2, max: 3, initial: -1}
guards:
  active: enabled and count > START
actions:
  report:
    params:
      - {name: mode, type: enum, ref: mode}
      - {name: count, type: int, min: START, max: 5}
      - {name: enabled, type: bool}
"""
    )
    assert machine.context["count"].min == "START"
    assert machine.context["mode"].values == ["idle", "running"]
    assert machine.constants["ENABLED"].value is True
    assert machine.guards["active"] == "enabled and count > START"
    assert [p.name for p in machine.actions["report"].params] == ["mode", "count", "enabled"]


@pytest.mark.parametrize(
    "extra",
    [
        "unknown: 1",
        "guards: {x: else}",
        "guards: {x: 1}",
        "guards: {else: true}",
        "context: {x: {type: int, initial: 0}}",
        "context: {x: {type: int, min: 0, initial: 0}}",
        "context: {x: {type: uint8, min: null, initial: 0}}",
        "context: {x: {type: uint8, initial: true}}",
        "context: {x: {type: bool, initial: 1}}",
        "context: {x: {type: float, initial: 0}}",
        "context: {x: {type: enum, values: [a, a], initial: a}}",
        "constants: {x: {type: int, value: 2, min: 0}}",
        "constants: {x: {type: enum, value: red}}",
        "actions: {a: {params: [{name: x, type: int}]}}",
        "actions: {a: {params: [{name: x, type: bool}, {name: x, type: bool}]}}",
        "final: [Ready, Ready]",
        "        target: null",
        "        target: 123",
        "        guard: '  '",
        "        actions: [{call: bad-name}]",
        "        typo: true",
    ],
)
def test_invalid_fields(extra: str) -> None:
    """Reject malformed declarations without coercing their input values."""
    with pytest.raises(ValidationError):
        Machine.from_yaml(BASE + extra)


@pytest.mark.parametrize(
    ("field", "value"),
    [("states", {}), ("states", {"Ready": {}}), ("events", []), ("events", ["a", "a"])],
)
def test_required_collections(field: str, value: object) -> None:
    """Require events, states and explicit transition lists."""
    data = Machine.from_yaml(BASE).model_dump()
    data[field] = value
    with pytest.raises(ValidationError) as caught:
        Machine.model_validate(data)
    assert caught.value.errors()[0]["loc"][0] == field


def test_yaml_errors() -> None:
    """Preserve duplicate-key diagnostics before Pydantic validation."""
    with pytest.raises(LoadError, match="SMAL1002"):
        Machine.from_yaml(BASE + "events: [tick]")


def test_schema() -> None:
    """Expose the structural schema for editor tooling."""
    schema = Machine.model_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"machine", "initial", "events", "states"}
