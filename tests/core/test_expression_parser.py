"""Expression precedence, grouping, source spans and syntax diagnostics."""

import sys

import pytest

from smal.core.diagnostics import SourceLocation, SourceSpan
from smal.core.expressions.lexer import LexError
from smal.core.expressions.nodes import Binary, BooleanLiteral, IntegerLiteral, Name, Unary
from smal.core.expressions.parser import ParseError, parse_expression


def test_precedence() -> None:
    """Check every precedence boundary in a single expression."""
    root = parse_expression("true or not x + 2 * -y < LIMIT and false")
    assert isinstance(root, Binary) and root.operator == "or"
    assert isinstance(root.left, BooleanLiteral) and root.left.value is True
    assert root.right.operator == "and"
    assert root.right.right.value is False
    negation = root.right.left
    assert isinstance(negation, Unary) and negation.operator == "not"
    comparison = negation.operand
    assert comparison.operator == "<" and comparison.right.name == "LIMIT"
    addition = comparison.left
    assert addition.operator == "+" and addition.left.name == "x"
    assert addition.right.operator == "*" and addition.right.left.value == 2
    assert addition.right.right.operator == "-"
    assert addition.right.right.operand.name == "y"


@pytest.mark.parametrize("operator", ["+", "-", "*", "and", "or"])
def test_left_associative(operator: str) -> None:
    """Repeated binary operators group from the left."""
    tree = parse_expression(f"a {operator} b {operator} c")
    assert tree.left.operator == tree.operator == operator
    assert tree.left.left.name == "a"
    assert tree.right.name == "c"


@pytest.mark.parametrize("operator", ["==", "!=", "<", ">", "<=", ">="])
def test_comparison(operator: str) -> None:
    """Parenthesized comparisons are distinct from ungrouped chains."""
    tree = parse_expression(f"(a {operator} b) == true")
    assert tree.left.operator == operator


def test_grouped_spans() -> None:
    """Include parentheses in the grouped span and retain child positions."""
    start = SourceLocation("a.smal", 5, 8)
    tree = parse_expression("(a +\n b) * 2", start=start)
    assert tree.operator == "*"
    assert tree.span == SourceSpan(start, SourceLocation("a.smal", 6, 8))
    assert tree.left.span == SourceSpan(start, SourceLocation("a.smal", 6, 4))
    assert tree.left.right.span.start == SourceLocation("a.smal", 6, 2)


def test_smal_lexemes() -> None:
    """Allow SMAL identifiers and decimal syntax independent of Python grammar."""
    tree = parse_expression("class--012")
    assert isinstance(tree.left, Name) and tree.left.name == "class"
    assert tree.operator == tree.right.operator == "-"
    assert isinstance(tree.right.operand, IntegerLiteral)
    assert tree.right.operand.value == 12


@pytest.mark.parametrize(
    ("text", "column"),
    [
        ("", 1),
        ("a +", 4),
        ("()", 2),
        ("a b", 3),
        ("a)", 2),
        ("a < b == c", 7),
        ("f(x)", 2),
        ("x ** y", 4),
        ("a + not b", 5),
        ("+1", 1),
        ("not", 4),
    ],
)
def test_invalid_syntax(text: str, column: int) -> None:
    """Point at the offending token or the insertion point at EOF."""
    with pytest.raises(ParseError) as caught:
        parse_expression(text)
    error = caught.value.diagnostic
    assert error.code == "SMAL1102"
    assert error.span.start.column == column


def test_missing_parenthesis() -> None:
    """Link the error to the unclosed opening parenthesis."""
    with pytest.raises(ParseError) as caught:
        parse_expression("x + (3")
    diagnostic = caught.value.diagnostic
    assert diagnostic.span.start.column == 7
    assert diagnostic.related[0].start.column == 5


def test_lexer_failure() -> None:
    """Retain lexical diagnostics."""
    with pytest.raises(LexError, match="SMAL1101"):
        parse_expression("count / 2")


def test_deep_nesting() -> None:
    """Turn recursion exhaustion into a syntax diagnostic."""
    with pytest.raises(ParseError, match="nesting"):
        parse_expression("-" * sys.getrecursionlimit() + "1")


def test_large_literal() -> None:
    """Report interpreter decimal conversion limits at the literal."""
    limit = sys.get_int_max_str_digits()
    if not limit:
        pytest.skip("No digit limit")
    with pytest.raises(ParseError, match="Integer literal"):
        parse_expression("9" * (limit + 1))
