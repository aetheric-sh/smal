"""Recursive descent parser for the SMAL expression grammar."""

from collections.abc import Callable
from dataclasses import replace
from typing import NoReturn, cast

from smal.core.diagnostics import Diagnostic, Severity, SourceLocation, SourceSpan
from smal.core.expressions.lexer import Token, TokenKind, tokenize
from smal.core.expressions.nodes import (
    Binary,
    BinaryOperator,
    BooleanLiteral,
    Expression,
    IntegerLiteral,
    Name,
    Unary,
    UnaryOperator,
)

_COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")


class ParseError(ValueError):
    """A syntax error in an expression."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        """Expose the originating diagnostic to callers."""
        self.diagnostic = diagnostic
        super().__init__(str(diagnostic))


class _Parser:
    def __init__(self, text: str, start: SourceLocation | None) -> None:
        """Keep one token of lookahead, including the final EOF marker."""
        self.tokens = tokenize(text, start=start)
        self.current = next(self.tokens)

    def advance(self) -> Token:
        token = self.current
        self.current = next(self.tokens)
        return token

    def fail(self, message: str, *related: SourceSpan) -> NoReturn:
        raise ParseError(
            Diagnostic("SMAL1102", Severity.ERROR, message, self.current.span, related)
        )

    def chain(self, operand: Callable[[], Expression], *operators: BinaryOperator) -> Expression:
        left = operand()
        while self.current.text in operators:
            operator = cast(BinaryOperator, self.advance().text)
            right = operand()
            left = Binary(left, operator, right, SourceSpan(left.span.start, right.span.end))
        return left

    def expression(self) -> Expression:
        return self.chain(self.conjunction, "or")

    def conjunction(self) -> Expression:
        return self.chain(self.negation, "and")

    def negation(self) -> Expression:
        if self.current.text == "not":
            return self.prefix("not", self.negation)
        left = self.sum()
        if self.current.text not in _COMPARISONS:
            return left
        operator = cast(BinaryOperator, self.advance().text)
        right = self.sum()
        if self.current.text in _COMPARISONS:
            self.fail("Chained comparisons are not allowed")
        return Binary(left, operator, right, SourceSpan(left.span.start, right.span.end))

    def sum(self) -> Expression:
        return self.chain(self.product, "+", "-")

    def product(self) -> Expression:
        return self.chain(self.unary, "*")

    def prefix(self, operator: UnaryOperator, operand: Callable[[], Expression]) -> Unary:
        start = self.advance().span.start
        child = operand()
        return Unary(operator, child, SourceSpan(start, child.span.end))

    def unary(self) -> Expression:
        if self.current.text == "-":
            return self.prefix("-", self.unary)
        token = self.current
        if token.kind is TokenKind.LPAREN:
            self.advance()
            inner = self.expression()
            if self.current.kind is not TokenKind.RPAREN:
                self.fail("Expected ')' to close the expression", token.span)
            end = self.advance().span.end
            return replace(inner, span=SourceSpan(token.span.start, end))
        if token.kind is TokenKind.INTEGER:
            try:
                value = int(token.text)
            except ValueError:
                self.fail("Integer literal is too long")
            result = IntegerLiteral(value, token.span)
        elif token.kind is TokenKind.BOOLEAN:
            result = BooleanLiteral(token.text == "true", token.span)
        elif token.kind is TokenKind.NAME:
            result = Name(token.text, token.span)
        else:
            self.fail("Expected an expression")
        self.advance()
        return result


def parse_expression(text: str, *, start: SourceLocation | None = None) -> Expression:
    """Parse one complete decoded expression, preserving grouped source spans.

    Lexical failures raise LexError. Grammar failures raise ParseError.
    Names and operand types are resolved during semantic validation.
    """
    parser = _Parser(text, start)
    try:
        result = parser.expression()
    except RecursionError:
        parser.fail("Expression nesting exceeds the parser limit")
    if parser.current.kind is not TokenKind.EOF:
        parser.fail(f"Unexpected {parser.current.text!r} after expression")
    return result
