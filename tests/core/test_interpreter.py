"""Pure dispatch, atomic updates, observability and machine errors."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
import typer

from smal import Machine
from smal.cli.commands import simulate as cli
from smal.core.interpreter import (
    Effect,
    RangeError,
    Result,
    dispatch,
    initial_configuration,
    simulate,
)
from smal.core.semantics import lower

EXAMPLES = Path(__file__).parents[2] / "examples"


@pytest.mark.parametrize(
    ("event", "state", "effects"),
    [("approve", "Approved", (Effect("publish", ()),)), ("reject", "Rejected", ())],
)
def test_completion(event: str, state: str, effects: tuple[Effect, ...]) -> None:
    """Each final state refuses every further declared event."""
    machine = lower(Machine.from_file(EXAMPLES / "review/review.smal"))
    first, *rest = simulate(machine, iter([event, *machine.events]))
    assert first.configuration.state == state
    assert first.result is Result.ACCEPTED
    assert first.effects == effects
    for step in rest:
        assert step.configuration == first.configuration
        assert step.result is Result.REFUSED
        assert not step.effects
    with pytest.raises(ValueError, match="Unknown event"):
        dispatch(machine, first.configuration, "unknown")


def test_pure_dispatch() -> None:
    """Reuse an immutable snapshot for independent runs and later state exploration."""
    machine = lower(Machine.from_file(EXAMPLES / "counter/counter.smal"))
    start = initial_configuration(machine)
    result = dispatch(machine, start, "increment")
    assert result == dispatch(machine, start, "increment")
    assert result.effects == (Effect("display", (1,)),)
    assert len({start, result.configuration, initial_configuration(machine)}) == 2
    assert dict(start.context) == {"count": 0}
    assert list(simulate(machine, [])) == []
    with pytest.raises(FrozenInstanceError):
        result.configuration.state = "Other"


def test_simultaneous_updates() -> None:
    """Evaluate both sides of a swap before exposing the new values to calls."""
    machine = lower(
        Machine.from_yaml("""
machine: Swap
initial: Ready
events: [swap]
context:
  x: {type: int8, initial: 2}
  y: {type: int8, initial: 7}
  enabled: {type: bool, initial: true}
actions:
  report:
    params:
      - {name: first, type: int8}
      - {name: second, type: int8}
      - {name: flag, type: bool}
states:
  Ready:
    transitions:
      - on: swap
        guard: enabled and not (x >= y or y == 0)
        update: {x: y, y: x}
        actions:
          - {call: report, args: [x, y, x > y]}
          - {call: report, args: [y, x, enabled]}
""")
    )
    swapped, refused = simulate(machine, ["swap", "swap"])
    assert dict(swapped.configuration.context) == {"x": 7, "y": 2, "enabled": True}
    assert swapped.effects == (Effect("report", (7, 2, True)), Effect("report", (2, 7, True)))
    assert refused.configuration == swapped.configuration
    assert refused.result is Result.REFUSED


def test_mathematical_intermediates() -> None:
    """Widen arithmetic before checking destination bounds."""
    machine = lower(
        Machine.from_yaml("""
machine: Exact
initial: Ready
events: [step]
context:
  x: {type: uint8, initial: 255}
states:
  Ready:
    transitions:
      - on: step
        guard: x == 255
        update: {x: -(x * 2) + 765}
""")
    )
    (step,) = simulate(machine, ["step"])
    assert step.result is Result.ACCEPTED
    assert dict(step.configuration.context)["x"] == 255


RISKY = """
machine: Checked
initial: Ready
final: [Done]
events: [step]
context:
  x: {type: uint8, max: 3, initial: 2}
actions:
  beep: {}
  show:
    params: [{name: value, type: uint8, max: 2}]
states:
  Ready:
    transitions:
      - on: step
        target: Done
        update: {x: x + 1}
        actions:
          - {call: beep}
          - {call: show, args: [x]}
  Done: {transitions: []}
"""


@pytest.mark.parametrize(("initial", "field"), [(2, "value"), (3, "x")])
def test_rollback(initial: int, field: str) -> None:
    """Force unresolved static checks and fail at the update or last call."""
    machine = lower(
        Machine.from_yaml(RISKY.replace("initial: 2", f"initial: {initial}")), search_limit=1
    )
    assert machine.warnings
    start = initial_configuration(machine)
    with pytest.raises(RangeError, match=f"{field} = {initial + 1} outside"):
        dispatch(machine, start, "step")
    assert start.state == "Ready" and dict(start.context) == {"x": initial}


def test_abort_trace(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Do not print a staged action or successful result for a failed step."""
    machine = lower(Machine.from_yaml(RISKY), search_limit=1)
    monkeypatch.setattr(cli, "load_machine", lambda path: machine)
    with pytest.raises(typer.Exit) as failure:
        cli.run(Path("checked.smal"), ["step"])
    assert failure.value.exit_code == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "outside 0..2" in output.err


def test_deep_shared_guards() -> None:
    """Evaluate a long guard chain without recursion or repeated subtree expansion."""
    guards = ["  g0: true"] + [f"  g{i}: g{i - 1} and g{i - 1}" for i in range(1, 550)]
    source = """machine: Deep
initial: Ready
events: [tick]
states:
  Ready:
    transitions: [{on: tick, guard: g549}]
guards:
"""
    machine = lower(Machine.from_yaml(source + "\n".join(guards)))
    assert dispatch(machine, initial_configuration(machine), "tick").result is Result.ACCEPTED
