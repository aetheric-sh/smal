"""Lexical grammar, keyword boundaries and decoded expression positions."""

from typing import get_args

import pytest

from smal.core.diagnostics import Severity, SourceLocation, SourceSpan
from smal.core.expressions.lexer import LexError, Token, TokenKind, tokenize
from smal.core.expressions.nodes import BinaryOperator, UnaryOperator


def test_operator_vocabulary() -> None:
    """Recognize every AST operator, including longest comparison matches."""
    operators = (*get_args(BinaryOperator), *get_args(UnaryOperator))
    *tokens, eof = tokenize(" ".join(operators))
    assert tuple(token.text for token in tokens) == operators
    assert all(token.kind is TokenKind.OPERATOR for token in tokens)
    assert eof.kind is TokenKind.EOF


def test_boundaries() -> None:
    """Keep keywords within identifiers and unary signs separate from digits."""
    tokens = tokenize("not(false or true)and counter_2>=-012")
    assert [(t.kind.value, t.text) for t in tokens] == [
        ("operator", "not"),
        ("lparen", "("),
        ("boolean", "false"),
        ("operator", "or"),
        ("boolean", "true"),
        ("rparen", ")"),
        ("operator", "and"),
        ("name", "counter_2"),
        ("operator", ">="),
        ("operator", "-"),
        ("integer", "012"),
        ("eof", ""),
    ]
    *names, _ = tokenize("android origin nothing true_ false1 elsewhere _x TRUE")
    assert all(t.kind is TokenKind.NAME for t in names)


@pytest.mark.parametrize("newline", ["\n", "\r", "\r\n"])
def test_source_positions(newline: str) -> None:
    """Use one-based columns and count a tab as one character."""
    start = SourceLocation("counter.smal", 8, 12)
    name, op, number, eof = tokenize(f"count <= {newline}\t2 ", start=start)

    def pos(line: int, column: int) -> SourceLocation:
        return SourceLocation(start.file, line, column)

    assert name.span == SourceSpan(start, pos(8, 17))
    assert op.span == SourceSpan(pos(8, 18), pos(8, 20))
    assert number.span == SourceSpan(pos(9, 2), pos(9, 3))
    assert eof == Token(TokenKind.EOF, "", SourceSpan(pos(9, 4), pos(9, 4)))


@pytest.mark.parametrize("text", ["", "   ", "("])
def test_incomplete_input(text: str) -> None:
    """Leave missing expressions and unmatched parentheses to the parser."""
    eof = list(tokenize(text))[-1]
    assert eof.kind is TokenKind.EOF
    assert eof.span.start.column == len(text) + 1


@pytest.mark.parametrize("bad", ["=", "!", "/", ".", "#", "é", "else", '"'])
def test_invalid_tokens(bad: str) -> None:
    """Reject unsupported punctuation, non-ASCII names and embedded fallback guards."""
    start = SourceLocation("test.smal", 4, 7)
    with pytest.raises(LexError) as caught:
        list(tokenize(f"x + {bad}", start=start))
    diagnostic = caught.value.diagnostic
    assert diagnostic.code == "SMAL1101"
    assert diagnostic.severity is Severity.ERROR
    assert diagnostic.span == SourceSpan(
        SourceLocation(start.file, 4, 11), SourceLocation(start.file, 4, 11 + len(bad))
    )
