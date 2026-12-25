"""Tests for source coordinates and diagnostic records."""

from dataclasses import FrozenInstanceError

import pytest

from smal.core.diagnostics import Diagnostic, Severity, SourceLocation, SourceSpan


@pytest.mark.parametrize(("line", "column"), [(0, 1), (1, 0), (-1, 2), (2, -1)])
def test_invalid_position(line: int, column: int) -> None:
    """Reject coordinates outside the one-based source grid."""
    with pytest.raises(ValueError, match="positive"):
        SourceLocation("machine.smal", line, column)


def test_missing_source_name() -> None:
    """Require an identifier even for in-memory input."""
    with pytest.raises(ValueError, match="file name"):
        SourceLocation("", 1, 1)


def test_span_boundaries() -> None:
    """Allow empty spans and multiline spans ending at a smaller column."""
    start = SourceLocation("<stdin>", 1, 8)
    end = SourceLocation("<stdin>", 2, 1)
    assert SourceSpan(start, start).end == start
    assert SourceSpan(start, end).end == end


@pytest.mark.parametrize(
    "end",
    [
        SourceLocation("other.smal", 3, 4),
        SourceLocation("machine.smal", 1, 9),
        SourceLocation("machine.smal", 2, 2),
    ],
)
def test_invalid_span(end: SourceLocation) -> None:
    """Reject reversed or cross-file ranges."""
    with pytest.raises(ValueError, match="Span"):
        SourceSpan(SourceLocation("machine.smal", 2, 3), end)


@pytest.fixture
def span() -> SourceSpan:
    """Return a span covering a name in a machine file."""
    return SourceSpan(SourceLocation("a.smal", 5, 3), SourceLocation("a.smal", 5, 8))


@pytest.mark.parametrize(
    ("severity", "label"),
    [(Severity.ERROR, "error"), (Severity.WARNING, "warning"), (Severity.INFO, "info")],
)
def test_primary_message(span: SourceSpan, severity: Severity, label: str) -> None:
    """Keep the code and location visible for every severity."""
    diagnostic = Diagnostic("SMAL1001", severity, "Example message", span)
    assert str(diagnostic) == f"a.smal:5:3: {label}[SMAL1001]: Example message"
    assert diagnostic.related == ()


def test_related_locations(span: SourceSpan) -> None:
    """Preserve the earlier declaration separately from the primary span."""
    earlier = SourceSpan(SourceLocation("a.smal", 1, 3), SourceLocation("a.smal", 1, 8))
    diagnostic = Diagnostic("SMAL1002", Severity.ERROR, "Duplicate key", span, (earlier,))
    assert diagnostic.related == (earlier,)
    assert diagnostic.span == span
    with pytest.raises(FrozenInstanceError):
        diagnostic.code = "SMAL1003"


@pytest.mark.parametrize("code", ["", "1001", "smal1001", "SMAL123", "SMAL12345", "SMAL12AB"])
def test_invalid_code(span: SourceSpan, code: str) -> None:
    """Require a consistent machine-readable identifier."""
    with pytest.raises(ValueError, match="code"):
        Diagnostic(code, Severity.ERROR, "Example message", span)


def test_blank_message(span: SourceSpan) -> None:
    """Require a human-readable explanation."""
    with pytest.raises(ValueError, match="message"):
        Diagnostic("SMAL1001", Severity.ERROR, "  ", span)
