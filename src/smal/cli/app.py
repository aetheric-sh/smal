"""Command-line interface for SMAL."""

from argparse import ArgumentParser
from importlib.metadata import version
from pathlib import Path

from smal.cli.validate import validate


def main() -> None:
    """Run the SMAL command-line interface."""
    parser = ArgumentParser(
        prog="smal", description="State Machine Abstraction Language", allow_abbrev=False
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('smal-lang')}")
    commands = parser.add_subparsers(dest="command")
    description = "Check YAML, machine structure, expressions and semantics"
    check = commands.add_parser("validate", help=description, description=description)
    check.add_argument("path", type=Path, metavar="FILE", help="SMAL machine file")
    args = parser.parse_args()
    if args.command == "validate":
        raise SystemExit(validate(args.path))
    parser.print_help()
