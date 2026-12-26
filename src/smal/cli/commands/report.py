"""Render validation evidence as readable text or JSON."""

from collections.abc import Iterator
from contextlib import nullcontext
from enum import StrEnum
from pathlib import Path
from shlex import join
from tempfile import TemporaryDirectory
from typing import Annotated

import typer

from smal.cli import display
from smal.cli.arguments import Configurations, Dispatches, MachineFile, Timeout
from smal.core.exploration import DEFAULT_CONFIGURATIONS, DEFAULT_DISPATCHES, Status
from smal.core.semantics.lowering import DEFAULT_SEARCH_LIMIT
from smal.report import Report, build_report


class ReportFormat(StrEnum):
    """Report output formats."""

    TEXT = "text"
    JSON = "json"


_STYLES = {
    "PASS": "bold green",
    "FAIL": "bold red",
    "INCONCLUSIVE": "bold yellow",
    "SKIPPED": "dim",
}


def _lines(report: Report) -> Iterator[tuple[str, str]]:
    yield f"SMAL {report.smal_version} validation report", "bold"
    yield report.input_file, "cyan"
    yield join(report.command), ""
    yield (
        "Limits   "
        + "  ".join(
            f"{name}={value if value is not None else 'unlimited'}"
            for name, value in report.limits.items()
        ),
        "",
    )
    yield f"Overall  {report.status}", _STYLES[report.status]
    yield "  ".join(f"{key}={n}" for key, n in report.summary.items()), ""
    last = None
    for check in report.checks:
        if check.stage != last:
            last = check.stage
            yield f"\n{last}", "bold cyan"
        yield f"  {check.status:<12}  {check.name}", _STYLES[check.status]
        yield f"    {check.detail}", ""
        for key, value in check.metrics.items():
            if isinstance(value, dict):
                value = ", ".join(f"{k}={v}" for k, v in value.items()) or "none"
            yield f"    {key.replace('_', ' ')} = {value}", ""
        if check.command:
            yield f"    {join(check.command)}", "dim"
        if check.location:
            yield f"    {check.location.start}", ""
        for diagnostic in check.diagnostics:
            yield f"    {diagnostic}", "yellow" if diagnostic.severity == "warning" else "red"
            for span in diagnostic.related:
                yield f"    {span.start}: note: related location", "dim"
    if report.trace is not None:
        yield "\nReplay", "bold cyan"
        yield report.replay or "Failure in the initial configuration (no inputs)", ""


def _write(path: Path, source: Path, content: str) -> None:
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.samefile(source))):
        raise OSError(f"{path}: choose a regular report file distinct from the input machine")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / "report"
        staged.write_text(content, encoding="utf-8", newline="\n")
        staged.replace(path)


def run(
    path: MachineFile,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output", "-o", metavar="FILE", help="Write the report to a file instead of stdout."
        ),
    ] = None,
    format_: Annotated[
        ReportFormat, typer.Option("--format", help="Report encoding.")
    ] = ReportFormat.TEXT,
    search_limit: Annotated[
        int, typer.Option(min=1, help="Interval checks per guard or range proof.")
    ] = DEFAULT_SEARCH_LIMIT,
    max_configurations: Configurations = DEFAULT_CONFIGURATIONS,
    max_dispatches: Dispatches = DEFAULT_DISPATCHES,
    timeout: Timeout = None,
) -> None:
    """Report validation, exploration and generated C verification results."""
    terminal = format_ == ReportFormat.TEXT and output is None
    try:
        with (
            display.progress("Validating and verifying the machine") if terminal else nullcontext()
        ):
            report = build_report(
                path,
                search_limit=search_limit,
                max_configurations=max_configurations,
                max_dispatches=max_dispatches,
                timeout=timeout,
            )
        if terminal:
            for line, style in _lines(report):
                display.message(line, style)
        else:
            content = (
                report.model_dump_json(indent=2)
                if format_ == ReportFormat.JSON
                else "\n".join(line for line, _ in _lines(report))
            )
            if output is None:
                print(content)
            else:
                _write(output, path, content + "\n")
    except OSError as error:
        display.error(str(error))
        raise typer.Exit(2) from error
    raise typer.Exit({Status.PASS: 0, Status.FAIL: 1, Status.INCONCLUSIVE: 3}[report.status])
