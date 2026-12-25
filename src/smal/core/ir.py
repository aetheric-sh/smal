"""Immutable, target-independent machine IR. Declared names are stable identifiers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TypeAlias

from smal.core.diagnostics import Diagnostic, SourceSpan

Value: TypeAlias = int | bool | str


@dataclass(frozen=True, slots=True)
class Domain:
    """Effective value domain and requested representation, including nominal enums."""

    kind: str
    representation: str
    minimum: int | None = None
    maximum: int | None = None
    members: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Expression:
    """Typed operation, literal or context read. Source metadata does not affect equality."""

    kind: str
    op: str
    span: SourceSpan = field(compare=False)
    args: tuple[Expression, ...] = ()
    value: Value | None = None
    definition: SourceSpan | None = field(default=None, compare=False)


@dataclass(frozen=True, slots=True)
class Binding:
    """A constant, context variable or parameter with its resolved declaration."""

    name: str
    domain: Domain
    span: SourceSpan = field(compare=False)
    initial: Value | None = None


@dataclass(frozen=True, slots=True)
class Action:
    """Declared effect signature in positional order."""

    name: str
    params: tuple[Binding, ...]
    span: SourceSpan = field(compare=False)


@dataclass(frozen=True, slots=True)
class Call:
    """Effect whose arguments read the updated context."""

    name: str
    args: tuple[Expression, ...]
    span: SourceSpan = field(compare=False)


@dataclass(frozen=True, slots=True)
class Transition:
    """Evaluate guard and simultaneous updates before ordered calls."""

    source: str
    event: str
    target: str
    guard: Expression
    updates: tuple[tuple[str, Expression], ...]
    actions: tuple[Call, ...]
    span: SourceSpan = field(compare=False)


@dataclass(frozen=True, slots=True)
class MachineIR:
    """Resolved machine with no mutable AST or backend-specific data."""

    name: str
    initial: str
    states: tuple[str, ...]
    events: tuple[str, ...]
    final: tuple[str, ...]
    constants: tuple[Binding, ...]
    context: tuple[Binding, ...]
    actions: tuple[Action, ...]
    transitions: tuple[Transition, ...]
    warnings: tuple[Diagnostic, ...] = field(compare=False)
    invariants: tuple[tuple[str, Expression], ...] = ()
