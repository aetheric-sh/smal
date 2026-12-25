"""Bridge YAML scalar values and SMAL expression syntax."""

from dataclasses import replace

from smal.core.ast.types import Expression as Scalar
from smal.core.diagnostics import SourceLocation, SourceSpan
from smal.core.expressions.lexer import LexError
from smal.core.expressions.nodes import BooleanLiteral, Expression, IntegerLiteral
from smal.core.expressions.parser import ParseError, parse_expression
from smal.core.loader import Document, YamlPath


def parse_scalar(value: Scalar, path: YamlPath, document: Document | None) -> Expression:
    """Parse a field with its YAML position, preserving native scalar types."""
    span = document.spans[path] if document else None
    if isinstance(value, (bool, int)):
        if span is None:
            start = SourceLocation("<expression>", 1, 1)
            span = SourceSpan(start, replace(start, column=1 + len(str(value))))
        if isinstance(value, bool):
            return BooleanLiteral(value, span)
        return IntegerLiteral(value, span)

    if span is None:
        return parse_expression(value)

    offset = int(path in document.quoted)
    start = replace(span.start, column=span.start.column + offset)
    if span.end == replace(start, column=start.column + len(value) + offset):
        return parse_expression(value, start=start)

    # Escapes and folded lines break the correspondence between character offsets
    # and file columns. Report the whole scalar instead of a misleading position.
    try:
        tree = parse_expression(value)
    except (LexError, ParseError) as error:
        raise type(error)(replace(error.diagnostic, span=span, related=())) from error
    return replace(tree, span=span)
