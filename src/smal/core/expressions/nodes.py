"""Immutable expression syntax before name resolution and type checking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypeAlias

from smal.core.diagnostics import SourceSpan

UnaryOperator: TypeAlias = Literal["-", "not"]
BinaryOperator: TypeAlias = Literal["+", "-", "*", "==", "!=", "<", "<=", ">", ">=", "and", "or"]


@dataclass(frozen=True, slots=True)
class IntegerLiteral:
    """An integer with no assumed storage width."""

    value: int
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class BooleanLiteral:
    """A Boolean distinct from the integers zero and one."""

    value: bool
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Name:
    """An unresolved reference to a symbol."""

    name: str
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Unary:
    """A prefix operation on one expression."""

    operator: UnaryOperator
    operand: Expression
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Binary:
    """An infix operation whose children preserve grouping and evaluation order."""

    left: Expression
    operator: BinaryOperator
    right: Expression
    span: SourceSpan


Expression: TypeAlias = IntegerLiteral | BooleanLiteral | Name | Unary | Binary
