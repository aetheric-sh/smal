"""State-space bounds and exhaustive breadth-first exploration of the reference IR."""

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from math import prod
from time import monotonic
from types import MappingProxyType

from smal.core.diagnostics import SourceSpan
from smal.core.interpreter import (
    Configuration,
    RangeError,
    Result,
    dispatch,
    initial_configuration,
    violated_invariant,
)
from smal.core.ir import MachineIR
from smal.core.semantics.ranges import bounds


@dataclass(frozen=True, slots=True)
class Estimate:
    """Factors in the reference configuration bound."""

    states: int
    domains: tuple[tuple[str, int], ...]
    events: int

    @property
    def configurations(self) -> int:
        """Count all state and context combinations, including unreachable ones."""
        return self.states * prod(size for _, size in self.domains)

    @property
    def dispatches(self) -> int:
        """Count one dispatch per configuration and declared event."""
        return self.configurations * self.events


def estimate(machine: MachineIR) -> Estimate:
    """Use effective domains, independent of storage width and constant declarations."""
    domains = []
    for binding in machine.context:
        lo, hi = bounds(binding.domain)
        domains.append((binding.name, hi - lo + 1))
    return Estimate(len(machine.states), tuple(domains), len(machine.events))


class Status(StrEnum):
    """Outcome of the reference property checks."""

    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"


class Property(StrEnum):
    """Reference properties checked during breadth-first exploration."""

    INVARIANTS = "Invariants"
    RANGES = "Runtime ranges"
    DEADLOCKS = "Deadlock freedom"
    REACHABILITY = "State reachability"


Parent = tuple[Configuration, str] | None


def _trace(parents: Mapping[Configuration, Parent], current: Configuration) -> tuple[str, ...]:
    reverse = []
    while (edge := parents[current]) is not None:
        current, event = edge
        reverse.append(event)
    return tuple(reversed(reverse))


@dataclass(frozen=True, slots=True)
class CheckResult:
    """Discovered configurations, shortest paths and observed per-input coverage."""

    status: Status
    estimate: Estimate
    predecessors: Mapping[Configuration, Parent]
    coverage: Mapping[str, int]
    reason: str = ""
    trace: tuple[str, ...] | None = None
    range_error: tuple[Configuration, str] | None = None
    violation: Property | None = None
    location: SourceSpan | None = None

    @property
    def dispatches(self) -> int:
        """Count all attempted inputs including refusals."""
        return sum(self.coverage.values())

    def trace_to(self, configuration: Configuration) -> tuple[str, ...]:
        """Recover a shortest input sequence to a discovered configuration."""
        return _trace(self.predecessors, configuration)


DEFAULT_CONFIGURATIONS = 100_000
DEFAULT_DISPATCHES = 1_000_000


def check(
    machine: MachineIR,
    *,
    max_configurations: int = DEFAULT_CONFIGURATIONS,
    max_dispatches: int = DEFAULT_DISPATCHES,
    timeout: float | None = None,
) -> CheckResult:
    """Explore each reachable configuration once. Measure timeout in seconds."""
    if max_configurations < 1:
        raise ValueError("max_configurations must be positive")
    bound = estimate(machine)
    deadline = None if timeout is None else monotonic() + timeout
    start = initial_configuration(machine)
    parents: dict[Configuration, Parent] = {start: None}
    coverage = dict.fromkeys(machine.events, 0)
    queue = deque([start])
    visited_states = set()
    remaining = max_dispatches

    def result(
        status: Status,
        reason: str = "",
        trace: tuple[str, ...] | None = None,
        range_error: tuple[Configuration, str] | None = None,
        violation: Property | None = None,
        location: SourceSpan | None = None,
    ) -> CheckResult:
        return CheckResult(
            status,
            bound,
            MappingProxyType(parents),
            MappingProxyType(coverage),
            reason,
            trace,
            range_error,
            violation,
            location,
        )

    failure = None

    def exhausted(reason: str) -> CheckResult:
        # A proven error remains a failure if the search for a shorter trace stops.
        if failure:
            return result(Status.FAIL, *failure)
        return result(Status.INCONCLUSIVE, reason)

    try:
        while queue:
            # A range error requires one more input than a violation in this layer.
            # Finish checking this depth before returning a longer counterexample.
            for _ in range(len(queue)):
                current = queue.popleft()
                visited_states.add(current.state)
                failed = violated_invariant(machine, current)
                if failed is not None:
                    return result(
                        Status.FAIL,
                        f"Invariant {failed!r} failed in {current.state}",
                        _trace(parents, current),
                        violation=Property.INVARIANTS,
                        location=dict(machine.invariants)[failed].span,
                    )
                accepted = False
                for event in machine.events:
                    if deadline is not None and monotonic() >= deadline:
                        return exhausted("Time limit reached")
                    if remaining <= 0:
                        return exhausted("Dispatch limit reached")
                    remaining -= 1
                    coverage[event] += 1
                    try:
                        step = dispatch(machine, current, event)
                    except RangeError as error:
                        if failure is None:
                            failure = (
                                str(error),
                                (*_trace(parents, current), event),
                                (current, event),
                                Property.RANGES,
                                error.span,
                            )
                        break
                    if deadline is not None and monotonic() >= deadline:
                        return exhausted("Time limit reached")
                    accepted |= step.result == Result.ACCEPTED
                    if failure and accepted:
                        break
                    successor = step.configuration
                    if successor in parents:
                        continue
                    if len(parents) >= max_configurations:
                        return exhausted("Configuration limit reached")
                    parents[successor] = (current, event)
                    queue.append(successor)
                else:
                    if not accepted and current.state not in machine.final:
                        return result(
                            Status.FAIL,
                            f"Deadlock in {current.state}",
                            _trace(parents, current),
                            violation=Property.DEADLOCKS,
                        )
            if failure:
                return result(Status.FAIL, *failure)
    except MemoryError:
        queue.clear()
        return exhausted("Memory exhausted")

    missing = sorted(set(machine.states) - visited_states)
    if missing:
        return result(
            Status.FAIL,
            "Unreachable states: " + ", ".join(missing),
            violation=Property.REACHABILITY,
        )
    return result(Status.PASS)
