"""Source positions and structured diagnostics shared by SMAL processing stages."""

import re
from dataclasses import dataclass, field
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class SourceLocation:
    """A one-based position in a file or named input such as <stdin>.

    Columns count Unicode code points. A tab counts as one character.
    """

    file: str
    line: int
    column: int

    def __post_init__(self) -> None:
        """Validate the source name and one-based coordinates."""
        if not self.file:
            raise ValueError("A source file name is required")
        if self.line < 1 or self.column < 1:
            raise ValueError("Line and column must be positive")

    def __str__(self) -> str:
        """Return a location suitable for a compiler diagnostic."""
        return f"{self.file}:{self.line}:{self.column}"


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """A range in one input, including start and excluding end.

    Equal endpoints mark an insertion point, including the end of input.
    """

    start: SourceLocation
    end: SourceLocation

    def __post_init__(self) -> None:
        """Check that the range is ordered within one input."""
        if self.start.file != self.end.file:
            raise ValueError("Span endpoints must belong to the same file")
        if (self.end.line, self.end.column) < (self.start.line, self.start.column):
            raise ValueError("Span end precedes its start")


class Severity(StrEnum):
    """Diagnostic severity as displayed by the CLI."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """A finding identified by a stable code independent of its message.

    Related spans can point to an earlier declaration or other members of a cycle.
    """

    code: str
    severity: Severity
    message: str
    span: SourceSpan
    related: tuple[SourceSpan, ...] = ()

    def __post_init__(self) -> None:
        """Validate the code format and require a nonblank message."""
        if not re.fullmatch(r"SMAL[0-9]{4}", self.code):
            raise ValueError("Diagnostic code must be SMAL followed by four digits")
        if not self.message.strip():
            raise ValueError("A diagnostic message is required")

    def __str__(self) -> str:
        """Format the primary finding without reading source files."""
        return f"{self.span.start}: {self.severity}[{self.code}]: {self.message}"


class ValidationPhase(StrEnum):
    """Sequential checks, in the order in which they become eligible."""

    YAML = "YAML decoding"
    STRUCTURE = "Machine structure and expression syntax"
    DECLARATIONS = "Declarations, references and types"
    GRAPH = "Initial and final states, targets and structural reachability"
    INVARIANTS = "Invariant expressions"
    TRANSITIONS = "Transitions, actions and guard determinism"
    RANGES = "Update and action argument bounds"


@dataclass(slots=True)
class ValidationProgress:
    """Track the last check entered, including when validation stops early."""

    phase: ValidationPhase = ValidationPhase.YAML
    predicates: int = 0
    guard_pairs: int = 0
    range_checks: int = 0
    warnings: list[Diagnostic] = field(default_factory=list)
