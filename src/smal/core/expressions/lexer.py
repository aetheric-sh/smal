"""Tokenize decoded SMAL expression text with half-open source spans."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from smal.core.diagnostics import Diagnostic, Severity, SourceLocation, SourceSpan


class TokenKind(StrEnum):
    """Syntactic categories. Operator spelling is retained in the token text."""

    NAME = "name"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    OPERATOR = "operator"
    LPAREN = "lparen"
    RPAREN = "rparen"
    EOF = "eof"


@dataclass(frozen=True, slots=True)
class Token:
    """One expression token with its original spelling."""

    kind: TokenKind
    text: str
    span: SourceSpan


class LexError(ValueError):
    """An invalid token in a SMAL expression."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        """Expose the source diagnostic to the parser."""
        self.diagnostic = diagnostic
        super().__init__(str(diagnostic))


_PATTERN = re.compile(
    r"(?P<newline>\r\n?|\n)"
    r"|(?P<space>[^\S\r\n]+)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<integer>[0-9]+)"
    r"|(?P<operator>==|!=|<=|>=|[+*<>-])"
    r"|(?P<lparen>\()|(?P<rparen>\))"
    r"|(?P<invalid>.)"
)
_KEYWORDS = {
    "true": TokenKind.BOOLEAN,
    "false": TokenKind.BOOLEAN,
    "and": TokenKind.OPERATOR,
    "or": TokenKind.OPERATOR,
    "not": TokenKind.OPERATOR,
}


def tokenize(text: str, *, start: SourceLocation | None = None) -> Iterator[Token]:
    """Yield tokens and a zero-width EOF relative to the first decoded character.

    The caller handles a standalone fallback guard before expression parsing.
    """
    pos = start or SourceLocation("<expression>", 1, 1)
    for match in _PATTERN.finditer(text):
        word = match.group()
        group = match.lastgroup
        if group == "newline":
            pos = SourceLocation(pos.file, pos.line + 1, 1)
            continue
        previous = pos
        pos = SourceLocation(pos.file, pos.line, pos.column + len(word))
        if group == "space":
            continue
        span = SourceSpan(previous, pos)
        if group == "invalid" or word == "else":
            message = f"Unexpected {word!r} in expression"
            raise LexError(Diagnostic("SMAL1101", Severity.ERROR, message, span))
        yield Token(_KEYWORDS.get(word, TokenKind(group)), word, span)
    yield Token(TokenKind.EOF, "", SourceSpan(pos, pos))
