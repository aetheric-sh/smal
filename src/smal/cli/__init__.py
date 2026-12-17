"""Console entry point for SMAL."""

from __future__ import annotations

import argparse

from smal.core.context import create_runtime


def main(argv: list[str] | None = None) -> int:
    """Dispatch shell tokens directly or start the interactive session."""
    runtime = create_runtime()
    parser = argparse.ArgumentParser(prog="smal", allow_abbrev=False)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    commands = ["repl: start an interactive session", *(f"{cmd.name}: {cmd.description}" for cmd in runtime.registry.commands())]
    parser.add_argument("arguments", nargs=argparse.REMAINDER, metavar="command", help=" / ".join(commands))
    options = parser.parse_args(argv)
    runtime.output_format = options.format
    name, *arguments = options.arguments or ["repl"]
    if name == "repl":
        from smal.repl.repl_main import SMALREPL

        argparse.ArgumentParser(prog="smal repl").parse_args(arguments)
        return SMALREPL(runtime=runtime).cmdloop()
    command = runtime.registry.resolve(name)
    if command is None:
        parser.error(f"unknown command: {name}")
    subparser = command.parser()
    subparser.prog = f"smal {name}"
    subparser.description = command.description
    response = command.execute(runtime, subparser.parse_args(arguments))
    print(response.render(runtime.output_format))
    return 0 if response.ok else 1
