"""Command-line interface for SMAL."""

from argparse import ArgumentParser
from importlib.metadata import version

from smal.cli.commands import analyze, check, generate, simulate, validate, verify


def main() -> None:
    """Run the SMAL command-line interface."""
    parser = ArgumentParser(
        prog="smal", description="State Machine Abstraction Language", allow_abbrev=False
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('smal-lang')}")
    commands = parser.add_subparsers()
    validate.register(commands)
    simulate.register(commands)
    analyze.register(commands)
    check.register(commands)
    generate.register(commands)
    verify.register(commands)

    args = parser.parse_args()
    if hasattr(args, "handler"):
        raise SystemExit(args.handler(args))
    parser.print_help()
