"""Command-line reporting for machine validation."""

import sys
from pathlib import Path

from smal.core.diagnostics import Severity
from smal.core.validation import validate_file


def validate(path: Path) -> int:
    """Return 0 for success, 1 for invalid input and 2 for file access errors."""
    try:
        diagnostics = validate_file(path)
    except OSError as error:
        print(f"{path}: {error.strerror}", file=sys.stderr)
        return 2

    for diagnostic in diagnostics:
        print(diagnostic, file=sys.stderr)
        for span in diagnostic.related:
            print(f"{span.start}: note: related location", file=sys.stderr)
    if any(d.severity == Severity.ERROR for d in diagnostics):
        return 1
    print(f"{path}: structure, expressions and semantics valid")
    return 0
