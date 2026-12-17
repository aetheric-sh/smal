"""Inspect the session command registry."""

from __future__ import annotations

from typing import TYPE_CHECKING

import cmd2
from pydantic import BaseModel

from smal.core.command import Command
from smal.core.render import Diagnostic, Response

if TYPE_CHECKING:
    from smal.core.context import Runtime


class Query(BaseModel):
    """An optional canonical name or alias."""

    name: str | None = None


class Entry(BaseModel):
    """Public command metadata."""

    name: str
    aliases: tuple[str, ...]
    provider: str
    description: str
    origin: str


class Catalog(BaseModel):
    """Available registered commands."""

    commands: list[Entry]

    def __str__(self) -> str:
        """Show names, aliases and provenance."""
        return "\n".join(f"{', '.join((c.name, *c.aliases))}  [{c.origin}]  {c.description}" for c in self.commands)


def _parser() -> cmd2.Cmd2ArgumentParser:
    parser = cmd2.Cmd2ArgumentParser()
    actions = parser.add_subparsers(required=True)
    actions.add_parser("list", help="List registered commands.")
    actions.add_parser("info", help="Inspect a command or alias.").add_argument("name")
    return parser


def _inspect(runtime: Runtime, args: Query) -> Response[Catalog]:
    commands = runtime.commands.commands() if args.name is None else [runtime.commands.resolve(args.name)]
    entries = [
        Entry(name=c.name, aliases=c.aliases, provider=c.provider, description=c.description, origin=runtime.command_origins.get(c.name, c.provider))
        for c in commands
        if c is not None
    ]
    diagnostics = () if entries else (Diagnostic(message=f"Unknown command {args.name!r}."),)
    return Response[Catalog](ok=bool(entries), data=Catalog(commands=entries), diagnostics=diagnostics)


COMMANDS = Command("commands", "core", "Inspect registered commands and their origins.", _parser, Query, _inspect)
