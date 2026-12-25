"""Command-line interface for SMAL."""

from argparse import ArgumentParser
from importlib.metadata import version


def main() -> None:
    """Run the SMAL command-line interface."""
    parser = ArgumentParser(
        prog="smal", description="State Machine Abstraction Language", allow_abbrev=False
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('smal-lang')}")
    parser.parse_args()
    parser.print_help()
