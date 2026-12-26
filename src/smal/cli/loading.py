"""Shared input handling for commands that require validated machines."""

from pathlib import Path

import typer

from smal.cli import display
from smal.core.ir import MachineIR
from smal.core.validation import ValidatedMachine, analyze_source


def load_validated(path: Path) -> ValidatedMachine:
    """Print diagnostics once and exit on file or validation errors."""
    try:
        machine, diagnostics = analyze_source(path)
    except OSError as error:
        display.error(f"{path}: {error.strerror}")
        raise typer.Exit(2) from error

    for diagnostic in diagnostics:
        display.diagnostic(diagnostic)
    if machine is None:
        raise typer.Exit(1)
    return machine


def load_machine(path: Path) -> MachineIR:
    """Return the validated IR for commands that only need execution semantics."""
    return load_validated(path).ir
