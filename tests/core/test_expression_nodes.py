"""Tests for immutable SMAL expression trees."""

from dataclasses import FrozenInstanceError

import pytest

from smal.core.diagnostics import SourceLocation, SourceSpan
from smal.core.expressions.nodes import Binary, BooleanLiteral, IntegerLiteral, Name, Unary


def span(start: int, end: int) -> SourceSpan:
    """Build a half-open span on the first line of an expression."""
    return SourceSpan(SourceLocation("guard", 1, start), SourceLocation("guard", 1, end))


def test_nested_guard() -> None:
    """Preserve the subexpressions of count < LIMIT and not locked."""
    comparison = Binary(Name("count", span(1, 6)), "<", Name("LIMIT", span(9, 14)), span(1, 14))
    negation = Unary("not", Name("locked", span(23, 29)), span(19, 29))
    guard = Binary(comparison, "and", negation, span(1, 29))

    assert guard.left.right.name == "LIMIT"
    assert guard.right.operand.span == span(23, 29)
    with pytest.raises(FrozenInstanceError):
        guard.operator = "or"


@pytest.mark.parametrize("value", [False, True])
def test_literal_identity(value: bool) -> None:
    """Keep Boolean and integer syntax distinct even when Python values compare equal."""
    location = span(1, 2)
    assert BooleanLiteral(value, location) != IntegerLiteral(int(value), location)
