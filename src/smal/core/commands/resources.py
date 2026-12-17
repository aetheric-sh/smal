"""Inspect resources discovered for the active workspace."""

from __future__ import annotations

from typing import TYPE_CHECKING

import cmd2
from pydantic import BaseModel

from smal.core.command import Command
from smal.core.render import Response
from smal.core.resources import RESOURCE_KINDS, ResourceKind

if TYPE_CHECKING:
    from smal.core.context import Runtime


class ListArgs(BaseModel):
    """Optional filter for the resource inventory."""

    kind: ResourceKind | None = None


class Inventory(BaseModel):
    """Relative resource identifiers grouped by kind."""

    resources: dict[ResourceKind, list[str]]

    def __str__(self) -> str:
        """Show one resource per line."""
        rows = [f"{kind}  {name}" for kind, names in self.resources.items() for name in names]
        return "\n".join(rows) or "No matching workspace resources."


def _parser() -> cmd2.Cmd2ArgumentParser:
    parser = cmd2.Cmd2ArgumentParser()
    listing = parser.add_subparsers(required=True).add_parser("list", help="List workspace resources by relative path.")
    listing.add_argument("kind", nargs="?", choices=RESOURCE_KINDS)
    return parser


def _list(runtime: Runtime, args: ListArgs) -> Response[Inventory]:
    kinds = (args.kind,) if args.kind else RESOURCE_KINDS
    data = Inventory(resources={kind: list(getattr(runtime.resources, kind)) for kind in kinds})
    return Response[Inventory](ok=True, data=data)


RESOURCES = Command("resources", "core", "Inspect workspace resources.", _parser, ListArgs, _list)
