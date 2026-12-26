"""Produce diagrams from validated SMAL machines."""

from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from smal.cli import display
from smal.cli.arguments import MachineFile
from smal.cli.loading import load_validated
from smal.cli.output import write_output
from smal.diagramming import render_mermaid


class DiagramFormat(StrEnum):
    """Available diagram source formats."""

    MERMAID = "mermaid"


def run(
    path: MachineFile,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            metavar="FILE",
            help="Write diagram source to a file instead of stdout.",
        ),
    ] = None,
    format_: Annotated[
        DiagramFormat, typer.Option("--format", help="Diagram source format.")
    ] = DiagramFormat.MERMAID,
) -> None:
    """Render a validated machine as a Mermaid state diagram."""
    machine = load_validated(path)
    render = {DiagramFormat.MERMAID: render_mermaid}[format_]
    content = render(machine.source)
    if output is None:
        typer.echo(content, nl=False)
        return
    try:
        write_output(output, path, content)
    except OSError as error:
        display.error(str(error))
        raise typer.Exit(2) from error
