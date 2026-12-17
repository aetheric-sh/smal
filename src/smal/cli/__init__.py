"""Console entry point for SMAL."""

from __future__ import annotations

import argparse
import sys
from contextlib import redirect_stdout
from pathlib import Path

from smal.core.context import create_runtime
from smal.core.workspace import find_workspace


def main(argv: list[str] | None = None) -> int:
    """Dispatch shell tokens directly or start the interactive session."""
    parser = argparse.ArgumentParser(prog="smal", allow_abbrev=False, add_help=False)
    parser.add_argument("-h", "--help", action="store_true", help="Show available commands and exit.")
    parser.add_argument("--format", choices=("text", "json"))
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--workspace", type=Path, metavar="PATH", help="Select a .smalws manifest or directory.")
    selection.add_argument("--no-workspace", action="store_true", help="Disable workspace discovery.")
    parser.add_argument(
        "--trust-plugin", "--trust-extension", action="append", type=Path, default=[], metavar="FILE", help="Allow a reviewed Python file for this invocation."
    )
    parser.add_argument(
        "--trust-entry-point", action="append", default=[], metavar="NAME", help="Allow an installed smal.plugins entry point for this invocation."
    )
    command_arg = parser.add_argument("arguments", nargs=argparse.REMAINDER, metavar="command")
    options = parser.parse_args(argv)
    # These operations must also work inside a directory with a broken manifest.
    standalone = options.arguments[:1] == ["trust"] or options.arguments[:2] in (["workspace", "init"], ["workspace", "validate"])
    try:
        runtime = create_runtime(
            options.format,
            workspace=None if standalone or options.no_workspace else find_workspace(options.workspace),
            trusted_files=frozenset(options.trust_plugin),
            trusted_entry_points=frozenset(options.trust_entry_point),
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    for warning in runtime.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    if options.help:
        command_arg.help = " / ".join(["repl: start an interactive session", *(f"{cmd.name}: {cmd.description}" for cmd in runtime.commands.commands())])
        parser.print_help()
        return 0
    name, *arguments = options.arguments or ["repl"]
    if name == "repl":
        from smal.repl.repl_main import SMALREPL

        argparse.ArgumentParser(prog="smal repl").parse_args(arguments)
        return SMALREPL(runtime=runtime).cmdloop()
    command = runtime.commands.resolve(name)
    if command is None:
        parser.error(f"unknown command: {name}")
    subparser = command.parser()
    subparser.prog = f"smal {name}"
    subparser.description = command.description
    parsed = subparser.parse_args(arguments)
    if name == "workspace" and parsed.operation == "validate" and parsed.path is None:
        parsed.path = options.workspace
        parsed.discover = not options.no_workspace
    with redirect_stdout(sys.stderr):
        response = command.execute(runtime, parsed)
    print(response.render(runtime.output_format))
    return 0 if response.ok else 1
