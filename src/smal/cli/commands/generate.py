"""Generate a C11 header and implementation from a validated SMAL machine."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import typer

from smal.cli import display
from smal.cli.arguments import Dispatch, MachineFile
from smal.cli.loading import load_machine
from smal.codegen import GeneratedFile
from smal.codegen.c import CBackend, COptions, CTypeError, DispatchStrategy


def _write(source: Path, output: Path, files: tuple[GeneratedFile, ...], force: bool) -> None:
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
    dispatch: Dispatch = DispatchStrategy.SWITCH,
) -> None:
    """Generate a C11 header and source file."""
    try:
        options = COptions(prefix=prefix, dispatch=dispatch)
    except ValueError as error:
        raise typer.BadParameter(str(error), param_hint="--prefix") from error
    machine = load_machine(path)
    try:
        with display.progress("Generating C11 header and source"):
            files = CBackend(options).generate(machine)
            _write(path, output, files, force)
    except CTypeError as error:
        display.diagnostic(error.diagnostic)
        raise typer.Exit(1) from error
    except OSError as error:
        display.error(str(error))
        raise typer.Exit(2) from error
    for artifact in files:
        display.message(str(output / artifact.path), "green")
