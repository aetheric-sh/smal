"""Generate a C11 header and implementation from a validated SMAL machine."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import typer
from jinja2 import TemplateError

from smal.cli import display
from smal.cli.arguments import Dispatch, MachineFile
from smal.cli.loading import load_machine
from smal.codegen import GeneratedFile
from smal.codegen.c import CBackend, COptions, CTypeError, DispatchStrategy
from smal.debug.format import Level


def _write(
    source: Path,
    output: Path,
    files: tuple[GeneratedFile, ...],
    force: bool,
    templates: tuple[Path, ...],
) -> None:
    """Check all destinations and stage changed files before publishing them."""
    output.mkdir(parents=True, exist_ok=True)
    pending = {}
    for artifact in files:
        path = output / artifact.path
        data = artifact.content.encode("utf-8")
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise OSError(f"{path}: expected a regular output file")
        if path.exists():
            if path.samefile(source):
                raise OSError(f"{path}: refusing to replace the input machine")
            if any(path.samefile(template) for template in templates):
                raise OSError(f"{path}: refusing to replace an input template")
            if path.read_bytes() == data:
                continue
            if not force:
                raise FileExistsError(f"{path}: contents differ, use --force to replace")
        pending[path] = data

    if pending:
        with TemporaryDirectory(dir=output) as directory:
            for path, data in pending.items():
                (Path(directory) / path.name).write_bytes(data)
            for path in pending:
                (Path(directory) / path.name).replace(path)


def run(
    path: MachineFile,
    output: Annotated[
        Path,
        typer.Option("--output", "-o", metavar="DIR", help="Output directory (created if needed)"),
    ],
    prefix: Annotated[
        str | None, typer.Option(metavar="NAME", help="Override the C symbol prefix only")
    ] = None,
    force: Annotated[bool, typer.Option("--force", help="Replace differing output files")] = False,
    trace: Level = Level.OFF,
    dispatch: Dispatch = DispatchStrategy.TABLE,
    template: Annotated[
        list[Path] | None,
        typer.Option(
            "--template",
            "-t",
            exists=True,
            dir_okay=False,
            readable=True,
            metavar="FILE",
            help="Render a trusted Jinja template instead of the standard C pair. Repeatable.",
        ),
    ] = None,
    filename: Annotated[
        str | None,
        typer.Option(
            "--filename", "-n", metavar="NAME", help="Output filename for a single custom template."
        ),
    ] = None,
) -> None:
    """Generate C11 files or render custom Jinja templates."""
    try:
        options = COptions(prefix=prefix, dispatch=dispatch, trace=trace)
    except ValueError as error:
        raise typer.BadParameter(str(error), param_hint="--prefix") from error
    machine = load_machine(path)
    try:
        templates = tuple(template or ())
        with display.progress("Generating code"):
            files = CBackend(options).generate(machine, templates=templates, filename=filename)
            _write(path, output, files, force, templates)
    except CTypeError as error:
        display.diagnostic(error.diagnostic)
        raise typer.Exit(1) from error
    except TemplateError as error:
        display.error(f"Template error: {error}")
        raise typer.Exit(1) from error
    except (OSError, ValueError) as error:
        display.error(str(error))
        raise typer.Exit(2) from error
    for artifact in files:
        display.message(str(output / artifact.path), "green")
