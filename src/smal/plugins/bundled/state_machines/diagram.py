"""Generate a Mermaid Markdown diagram from a state machine."""

from __future__ import annotations  # Until Python 3.14

import os
import platform
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import cmd2
import yaml
from pydantic import BaseModel

from smal.core.command import Command
from smal.core.render import Diagnostic, Response
from smal.diagramming.mermaid import render_mermaid_markdown
from smal.repl.completers import machine_completer
from smal.repl.helpers import get_persistence

if TYPE_CHECKING:
    from smal.core.context import Runtime
    from smal.schemas.machine import Machine


def parser() -> cmd2.Cmd2ArgumentParser:
    """Build a fresh parser for CLI and interactive dispatch."""
    result = cmd2.Cmd2ArgumentParser()
    result.add_argument("output_dir", type=Path, completer=cmd2.Cmd.path_complete, help="Directory to output the generated diagram.")
    result.add_argument(
        "-m",
        "--machine",
        type=str,
        completer=machine_completer,
        help="The name of the state machine to generate a diagram for, or a path to a SMAL file. If not provided, the active machine will be used.",
    )
    result.add_argument("-o", "--open", action="store_true", help="Open the generated diagram after creation.")
    result.add_argument("-f", "--force", action="store_true", help="Replace the existing diagram file.")
    result.add_argument("-t", "--title", action="store_true", help="Include the state machine title in the diagram.")
    result.add_argument(
        "-r",
        "--orientation",
        choices=["lr", "tb"],
        default="lr",
        help="The orientation of the diagram, either lr (left-right) or tb (top-bottom).",
    )
    return result


class DiagramArgs(BaseModel):
    """Model describing the arguments to the diagram command."""

    output_dir: Path
    machine: str | None = None
    open: bool = False
    force: bool = False
    title: bool = False
    orientation: Literal["lr", "tb"] = "lr"


class DiagramResult(BaseModel):
    """Report the generated file even if launching its viewer failed."""

    file: Path | None = None
    opened: bool = False

    def __str__(self) -> str:
        """Summarize the generated artifact."""
        return f"Diagram generated successfully: {self.file}" if self.file else "Diagram generation failed."


def _machine(runtime: Runtime, selection: str | None) -> Machine:
    if selection is None:
        if runtime.active_machine is None:
            raise ValueError("No active machine found. Use --machine with a machine name or SMAL file.")
        return runtime.active_machine
    path: Path | None = Path(selection)
    if not path.is_file():
        path = runtime.resources.machine_path(selection) or get_persistence().machine_paths.get(selection)
    if path is None:
        raise ValueError(f"The specified machine name or path does not exist: {selection}")
    return runtime.load_machine(path)


def _open_document(path: Path) -> None:
    absolute_path = path.resolve()
    system = platform.system()
    if system == "Windows":
        os.startfile(absolute_path)  # noqa: S606 - Open the generated Markdown document.
    else:
        subprocess.run(["open" if system == "Darwin" else "xdg-open", str(absolute_path)], check=True, stdout=subprocess.DEVNULL)


def diagram(runtime: Runtime, args: DiagramArgs) -> Response[DiagramResult]:
    """Render a machine without changing the current selection."""
    result = DiagramResult()
    try:
        machine = _machine(runtime, args.machine)
        path = args.output_dir / f"{machine.name}_diagram.md".lower()
        markdown = render_mermaid_markdown(
            machine,
            direction="LR" if args.orientation == "lr" else "TB",
            title=machine.name if args.title else "",
            theme="dark",
        )
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with path.open("w" if args.force else "x", encoding="utf-8") as output:
            output.write(markdown)
        result.file = path
    except FileExistsError as exc:
        message = f"Use --force to replace an existing diagram file. {exc}"
        return Response[DiagramResult](ok=False, data=result, diagnostics=(Diagnostic(message=message),))
    except (OSError, ValueError, TypeError, yaml.YAMLError) as exc:
        return Response[DiagramResult](ok=False, data=result, diagnostics=(Diagnostic(message=str(exc)),))
    if args.open:
        try:
            _open_document(path)
            result.opened = True
        except (OSError, subprocess.CalledProcessError) as exc:
            message = f"Failed to open diagram {path}: {exc}"
            return Response[DiagramResult](ok=False, data=result, diagnostics=(Diagnostic(message=message),))
    return Response[DiagramResult](ok=True, data=result)


DIAGRAM = Command("diagram", "state_machines", "Generate a Mermaid Markdown state machine diagram.", parser, DiagramArgs, diagram)
