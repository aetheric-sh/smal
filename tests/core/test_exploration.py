"""Exact checks, replayable failures and generated finite machines."""

from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from smal import Machine
from smal.core import exploration
from smal.core.exploration import Status, check, estimate
from smal.core.interpreter import RangeError, Verdict, dispatch, initial_configuration, simulate
from smal.core.semantics import SemanticError, lower

FIXTURES = Path(__file__).parents[1] / "fixtures/exploration"
EXAMPLES = Path(__file__).parents[2] / "examples"


def test_counter() -> None:
    """Cover four reachable configurations and both inputs including refusals."""
    machine = lower(Machine.from_file(FIXTURES / "counter.smal"))
    result = check(machine, max_configurations=4, max_dispatches=8)
    assert result.status is Status.PASS
    assert result.estimate.configurations == 8
    assert result.estimate.dispatches == 16
    assert len(result.predecessors) == 4
    assert result.dispatches == 8
    assert result.coverage == {"increment": 4, "reset": 4}
    for config in result.predecessors:
        trace = result.trace_to(config)
        assert trace == ("increment",) * dict(config.context)["count"]
        end = initial_configuration(machine)
        for step in simulate(machine, trace):
            end = step.configuration
        assert end == config


@pytest.mark.parametrize(
    ("name", "bound", "actual"),
    [("traffic_light", 12, 5), ("review", 3, 3), ("turnstile", 2, 2), ("counter", 3, 3)],
)
def test_examples(name: str, bound: int, actual: int) -> None:
    """Include final configurations and count all inputs regardless of verdict."""
    machine = lower(Machine.from_file(EXAMPLES / name / f"{name}.smal"))
    result = check(machine)
    assert result.status is Status.PASS
    assert estimate(machine).configurations == bound
    assert len(result.predecessors) == actual
    assert result.dispatches == actual * len(machine.events)


def test_shortest_deadlock() -> None:
    """Prefer the one-step path to a deadlock over the two-step path."""
    machine = lower(Machine.from_file(FIXTURES / "deadlock.smal"))
    result = check(machine)
    assert result.status is Status.FAIL
    assert result.trace == ("shortcut",)
    (step,) = simulate(machine, result.trace)
    assert all(
        dispatch(machine, step.configuration, e).verdict is Verdict.REFUSED for e in machine.events
    )


def test_unreachable() -> None:
    """Declare unreachability only after exhausting the queue."""
    source = (
        (FIXTURES / "invariant.smal")
        .read_text()
        .replace(
            "      - on: deliver",
            "      - {on: deliver}\n      - on: deliver\n        guard: false",
        )
    )
    result = check(lower(Machine.from_yaml(source)))
    assert result.status is Status.FAIL
    assert result.reason == "Unreachable states: Delivered"
    assert result.trace is None


def test_invariants() -> None:
    """Check initial and final configurations and require Boolean predicates."""
    source = (FIXTURES / "invariant.smal").read_text()
    result = check(lower(Machine.from_yaml(source)))
    assert result.status is Status.FAIL and result.trace == ("deliver",)
    assert "payment_required" in result.reason
    assert check(lower(Machine.from_yaml(source.replace("not sent or paid", "paid")))).trace == ()
    with pytest.raises(SemanticError, match="Expected bool"):
        lower(Machine.from_yaml(source.replace("not sent or paid", "1 + 2")))


def test_range_failure() -> None:
    """Replay an actual range error left unresolved by static analysis."""
    machine = lower(
        Machine.from_yaml("""
machine: Risk
initial: Ready
events: [tick]
context:
  n: {type: uint8, max: 1, initial: 0}
states:
  Ready:
    transitions:
      - on: tick
        update: {n: n + 1}
"""),
        search_limit=1,
    )
    result = check(machine)
    assert result.status is Status.FAIL
    assert result.trace == ("tick", "tick")
    with pytest.raises(RangeError):
        list(simulate(machine, result.trace))


def test_resource_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never report partial exploration as a proof."""
    machine = lower(Machine.from_file(FIXTURES / "counter.smal"))
    assert check(machine, max_configurations=3).status is Status.INCONCLUSIVE
    assert check(machine, max_dispatches=7).status is Status.INCONCLUSIVE
    assert check(machine, timeout=0).status is Status.INCONCLUSIVE

    def exhausted(*args):
        raise MemoryError

    monkeypatch.setattr(exploration, "dispatch", exhausted)
    assert check(machine).status is Status.INCONCLUSIVE


@settings(max_examples=50, deadline=None)
@given(limit=st.integers(1, 15), stride=st.integers(1, 5), initial=st.integers(0, 10))
def test_generated_counters(limit: int, stride: int, initial: int) -> None:
    """Compare the explorer with independent reachability for small bounded counters."""
    initial %= limit + 1
    machine = lower(
        Machine.model_validate(
            {
                "machine": "Generated",
                "initial": "Ready",
                "events": ["advance", "reset"],
                "context": {"n": {"type": "uint8", "max": limit, "initial": initial}},
                "states": {
                    "Ready": {
                        "transitions": [
                            {
                                "on": "advance",
                                "guard": f"n + {stride} <= {limit}",
                                "update": {"n": f"n + {stride}"},
                            },
                            {"on": "reset", "update": {"n": 0}},
                        ]
                    }
                },
            }
        )
    )
    result = check(machine)
    expected = set(range(0, limit + 1, stride)) | set(range(initial, limit + 1, stride))
    assert result.status is Status.PASS
    assert {dict(c.context)["n"] for c in result.predecessors} == expected
    assert len(expected) <= result.estimate.configurations == limit + 1
    assert result.dispatches == 2 * len(expected)


def test_failure_depth_order() -> None:
    """Prefer an invariant failure at depth one over an error at depth two."""
    source = """
machine: Paths
initial: Start
events: [a, b, c]
context:
  x: {type: uint8, initial: 255}
  ok: {type: bool, initial: true}
invariants: {safe: ok}
states:
  Start:
    transitions:
      - {on: a, target: A}
      - {on: b, target: B}
      - {on: c, target: C, update: {ok: false}}
  A:
    transitions:
      - {on: a, update: {x: x + 1}}
  B:
    transitions:
      - {on: b}
  C:
    transitions:
      - {on: c}
"""
    machine = lower(Machine.from_yaml(source), search_limit=1)
    assert check(machine).trace == ("c",)
    assert check(machine, max_dispatches=4).trace == ("a", "a")
    both = source.replace("- {on: b}", "- {on: b, update: {x: x + 1}}")
    assert check(lower(Machine.from_yaml(both), search_limit=1)).trace == ("c",)


def test_deadline_after_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """An individual dispatch may use the rest of a time budget."""
    machine = lower(Machine.from_file(FIXTURES / "counter.smal"))
    with pytest.raises(ValueError, match="max_configurations"):
        check(machine, max_configurations=0)
    ticks = iter([0, 0, 2])
    monkeypatch.setattr(exploration, "monotonic", lambda: next(ticks))
    assert check(machine, timeout=1).status is Status.INCONCLUSIVE
