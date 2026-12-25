"""Command-line reporting for machine validation."""

from argparse import Namespace
from pathlib import Path

from smal.cli.loading import load_machine


def register(commands) -> None:
    """Register the validate subcommand and its handler."""
    description = "Check YAML, machine structure, expressions and semantics"
    parser = commands.add_parser("validate", help=description, description=description)
    parser.add_argument("path", type=Path, metavar="FILE", help="SMAL machine file")
    parser.set_defaults(handler=run)


def run(args: Namespace) -> int:
    """Return 0 for success, 1 for invalid input and 2 for file access errors."""
    path = args.path
    load_machine(path)
    print(f"{path}: structure, expressions and semantics valid")
    return 0
