"""Generate a C11 header and implementation from a validated SMAL machine."""

import sys
from argparse import ArgumentTypeError, Namespace
from pathlib import Path
from tempfile import TemporaryDirectory

from smal.cli.loading import load_machine
from smal.codegen import GeneratedFile
from smal.codegen.c import CBackend, COptions, CTypeError


def _prefix(value: str) -> COptions:
    try:
        return COptions(prefix=value)
    except ValueError as error:
        raise ArgumentTypeError(str(error)) from error


def register(commands) -> None:
    """Register C generation and output options."""
    description = "Generate a C11 header and source file"
    parser = commands.add_parser("generate", help=description, description=description)
    parser.add_argument("path", type=Path, metavar="FILE", help="SMAL machine file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        metavar="DIR",
        help="Output directory (created if needed)",
    )
    parser.add_argument(
        "--prefix",
        type=_prefix,
        dest="options",
        default=COptions(),
        metavar="NAME",
        help="Override the C symbol prefix only",
    )
    parser.add_argument("--force", action="store_true", help="Replace differing output files")
    parser.set_defaults(handler=run)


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


def run(args: Namespace) -> int:
    """Generate in memory before touching the output directory."""
    machine = load_machine(args.path)
    try:
        files = CBackend(args.options).generate(machine)
        _write(args.path, args.output, files, args.force)
    except CTypeError as error:
        print(error.diagnostic, file=sys.stderr)
        return 1
    except OSError as error:
        print(error, file=sys.stderr)
        return 2
    for artifact in files:
        print(args.output / artifact.path)
    return 0
