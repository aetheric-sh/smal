"""Navigate recorded inputs without replaying side effects."""

from collections.abc import Iterable

from smal.core.interpreter import (
    Configuration,
    Observation,
    RangeError,
    dispatch,
    initial_configuration,
)
from smal.core.ir import MachineIR


class Session:
    """Keep an active prefix and a replaceable tail of recorded inputs."""

    def __init__(self, machine: MachineIR, events: Iterable[str] = ()):
        """Start before the first input."""
        self.machine = machine
        self.events = list(events)
        self.history: list[Observation] = []
        self.breakpoints: set[str] = set()
        self.watches: set[str] = set()

    @property
    def current(self) -> Configuration:
        """Return the last committed snapshot."""
        if not self.history:
            return initial_configuration(self.machine)
        last = self.history[-1]
        return last.step.configuration if last.step else last.before

    def send(self, event: str) -> Observation:
        """Replace the remaining recording with a new input."""
        position = len(self.history)
        self._apply(event)
        self.events[position:] = [event]
        return self.history[-1]

    def _apply(self, event: str) -> None:
        try:
            dispatch(self.machine, self.current, event, observer=self.history.append)
        except RangeError:
            # The observation retains the failure and the unchanged snapshot.
            pass

    def advance(self, *, continuous: bool = False) -> None:
        """Step once or stop after a breakpoint, watch change or error."""
        while len(self.history) < len(self.events):
            self._apply(self.events[len(self.history)])
            last = self.history[-1]
            if (
                not continuous
                or last.error
                or last.event in self.breakpoints
                or self.current.state in self.breakpoints
                or any(k in self.watches for k, _ in last.changes)
            ):
                break

    def back(self) -> None:
        """Move back one input while preserving the recording."""
        if self.history:
            self.history.pop()

    def reset(self) -> None:
        """Rewind to the initial configuration."""
        self.history.clear()
