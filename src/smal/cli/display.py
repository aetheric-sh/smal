"""Render interactive CLI output without styling pipes or machine-readable data."""

import os
import sys
from contextlib import AbstractContextManager, nullcontext
from typing import TextIO

from rich import box
from rich.console import Console
from rich.table import Table

from smal.core.diagnostics import Diagnostic, Severity


def interactive(stream: TextIO) -> bool:
    """Respect explicit plain output even if the environment forces color."""
    return (
        stream.isatty()
        and not os.getenv("CI")
        and not os.getenv("GITHUB_ACTIONS")
        and "NO_COLOR" not in os.environ
        and os.getenv("TERM") != "dumb"
    )


def _console(stream: TextIO) -> Console:
    return Console(file=stream, markup=False, highlight=False)


def message(text: str, style: str = "", *, stderr: bool = False) -> None:
    """Treat paths, diagnostic text and compiler output as literal strings."""
    stream = sys.stderr if stderr else sys.stdout
    if interactive(stream):
        _console(stream).print(text, style=style, soft_wrap=True)
    else:
        print(text, file=stream)


def error(text: str) -> None:
    """Write a failure to the diagnostic channel."""
    message(text, "bold red", stderr=True)


def diagnostic(finding: Diagnostic) -> None:
    """Keep compiler-style locations and all related spans on stderr."""
    styles = {Severity.ERROR: "bold red", Severity.WARNING: "yellow", Severity.INFO: "cyan"}
    message(str(finding), styles[finding.severity], stderr=True)
    for span in finding.related:
        message(f"{span.start}: note: related location", "dim", stderr=True)


def summary(title: str, rows: dict[str, int]) -> None:
    """Display numeric results as a table or the existing line-oriented format."""
    if not interactive(sys.stdout):
        for label, value in rows.items():
            print(f"{label}: {value}")
        sys.stdout.flush()
        return
    table = Table(title=title, show_header=False, box=box.ROUNDED, title_justify="left")
    table.add_column(style="cyan")
    table.add_column(justify="right", style="bold")
    for label, value in rows.items():
        table.add_row(label.strip(), str(value))
    _console(sys.stdout).print(table)


def progress(description: str) -> AbstractContextManager:
    """Show transient status only for a fully interactive command."""
    if interactive(sys.stdout) and interactive(sys.stderr):
        return _console(sys.stderr).status(description)
    return nullcontext()
