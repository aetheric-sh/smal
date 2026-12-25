"""Shared input handling for commands that require validated machines."""

import sys
from pathlib import Path

from smal.core.ir import MachineIR
from smal.core.validation import analyze_file


def load_machine(path: Path) -> MachineIR:
    """Print diagnostics once and exit on file or validation errors."""
    try:
        machine, diagnostics = analyze_file(path)
    except OSError as error:
        print(f"{path}: {error.strerror}", file=sys.stderr)
        raise SystemExit(2) from error

    for diagnostic in diagnostics:
        print(diagnostic, file=sys.stderr)
        for span in diagnostic.related:
            print(f"{span.start}: note: related location", file=sys.stderr)
    if machine is None:
        raise SystemExit(1)
    return machine
