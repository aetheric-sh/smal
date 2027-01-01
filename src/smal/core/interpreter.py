"""Pure reference execution of validated SMAL machines."""

import operator
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum

from smal.core.diagnostics import SourceSpan
from smal.core.ir import Binding, Expression, MachineIR, Value


@dataclass(frozen=True, slots=True)
class Configuration:
    """A hashable state and context in canonical declaration order."""

    state: str
    context: tuple[tuple[str, Value], ...]


class Result(StrEnum):
    """Whether a declared event was consumed."""

    ACCEPTED = "accepted"
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class Effect:
    """An observable action with evaluated positional arguments."""

    name: str
    args: tuple[Value, ...]


@dataclass(frozen=True, slots=True)
class Step:
    """One completed dispatch including its resulting configuration."""

    event: str
    result: Result
    configuration: Configuration
    effects: tuple[Effect, ...] = ()


class RangeError(ArithmeticError):
    """A runtime bound violation. No state or effects are committed."""

    def __init__(self, message: str, span: SourceSpan | None = None) -> None:
        """Expose the offending expression to diagnostic consumers."""
        super().__init__(message)
        self.span = span


_BINARY = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def _evaluate(expression: Expression, context: dict[str, Value]) -> Value:
    # Shared named guards form a DAG. Cache only within this context evaluation.
    memo: dict[int, Value] = {}

    # Evaluate left to right without using Python's call stack for nested guards.
    pending = [expression]
    while pending:
        node = pending[-1]
        if node.op == "literal":
            result = node.value
        elif node.op == "read":
            result = context[node.value]
        elif id(node.args[0]) not in memo:
            pending.append(node.args[0])
            continue
        else:
            left = memo[id(node.args[0])]
            if node.op == "not":
                result = not left
            elif len(node.args) == 1:
                result = -left
            elif (node.op == "and" and not left) or (node.op == "or" and left):
                result = left
            elif id(node.args[1]) not in memo:
                pending.append(node.args[1])
                continue
            else:
                right = memo[id(node.args[1])]
                result = right if node.op in ("and", "or") else _BINARY[node.op](left, right)
        memo[id(node)] = result
        pending.pop()
    return memo[id(expression)]


def violated_invariant(machine: MachineIR, configuration: Configuration) -> str | None:
    """Return the first failed invariant label, if any."""
    context = dict(configuration.context)
    for name, predicate in machine.invariants:
        if not _evaluate(predicate, context):
            return name
    return None


def _checked(binding: Binding, expr: Expression, context: dict[str, Value]) -> Value:
    value = _evaluate(expr, context)
    domain = binding.domain
    if domain.kind == "int" and not domain.minimum <= value <= domain.maximum:
        raise RangeError(
            f"{expr.span.start}: {binding.name} = {value} outside "
            f"{domain.minimum}..{domain.maximum}",
            expr.span,
        )
    return value


def initial_configuration(machine: MachineIR) -> Configuration:
    """Start a fresh run with the declared initial values and no effects."""
    return Configuration(machine.initial, tuple((b.name, b.initial) for b in machine.context))


@dataclass(frozen=True, slots=True)
class Observation:
    """One attempted dispatch. Transition IDs index MachineIR.transitions."""

    before: Configuration
    event: str
    guards: tuple[tuple[int, bool], ...]
    selected: int | None
    step: Step | None
    error: RangeError | None = None

    @property
    def changes(self) -> tuple[tuple[str, Value], ...]:
        """Return only committed changes in declaration order."""
        if self.step is None:
            return ()
        old = dict(self.before.context)
        return tuple((k, v) for k, v in self.step.configuration.context if old[k] != v)


Observer = Callable[[Observation], None]


def dispatch(
    machine: MachineIR,
    configuration: Configuration,
    event: str,
    *,
    observer: Observer | None = None,
) -> Step:
    """Apply one declared input and optionally publish a single observation."""
    if event not in machine.events:
        raise ValueError(f"Unknown event {event!r}")
    before = dict(configuration.context)
    guards = []
    for index, transition in enumerate(machine.transitions):
        if transition.source != configuration.state or transition.event != event:
            continue
        passed = bool(_evaluate(transition.guard, before))
        if observer is not None:
            guards.append((index, passed))
        if not passed:
            continue
        try:
            # Keep all staged data local until every assignment and argument is safe.
            after = before.copy()
            variables = {binding.name: binding for binding in machine.context}
            for name, expr in transition.updates:
                after[name] = _checked(variables[name], expr, before)

            actions = {action.name: action for action in machine.actions}
            effects = []
            for call in transition.actions:
                params = actions[call.name].params
                args = tuple(
                    _checked(param, expr, after)
                    for param, expr in zip(params, call.args, strict=True)
                )
                effects.append(Effect(call.name, args))
            next_configuration = Configuration(transition.target, tuple(after.items()))
        except RangeError as error:
            if observer is not None:
                observer(Observation(configuration, event, tuple(guards), index, None, error))
            raise
        step = Step(event, Result.ACCEPTED, next_configuration, tuple(effects))
        if observer is not None:
            observer(Observation(configuration, event, tuple(guards), index, step))
        return step

    step = Step(event, Result.REFUSED, configuration)
    if observer is not None:
        observer(Observation(configuration, event, tuple(guards), None, step))
    return step


def simulate(
    machine: MachineIR, events: Iterable[str], *, observer: Observer | None = None
) -> Iterator[Step]:
    """Yield a fresh run in input order, including refusals."""
    configuration = initial_configuration(machine)
    for event in events:
        step = dispatch(machine, configuration, event, observer=observer)
        configuration = step.configuration
        yield step
