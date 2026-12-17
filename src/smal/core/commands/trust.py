"""Inspect and manage explicit persistent approvals."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import cmd2
from pydantic import BaseModel

from smal.core.command import Command
from smal.core.render import Diagnostic, Response
from smal.core.trust import TrustStore, entry_identity, resolve_entry

if TYPE_CHECKING:
    from smal.core.context import Runtime


class TrustArgs(BaseModel):
    """Only explicitly named files and entry points can receive approval."""

    operation: Literal["list", "add", "remove"]
    source: str | None = None
    entry_point: bool = False


class TrustResult(BaseModel):
    """User-visible persistent approvals."""

    message: str
    approvals: TrustStore | None = None

    def __str__(self) -> str:
        """Show stored fingerprints alongside their source."""
        rows = [self.message]
        if self.approvals:
            rows.extend(f"file  {path}  {digest}" for path, digest in self.approvals.files.items())
            rows.extend(f"entry point  {name}  {value}" for name, value in self.approvals.entry_points.items())
        return "\n".join(rows)


def _parser() -> cmd2.Cmd2ArgumentParser:
    parser = cmd2.Cmd2ArgumentParser()
    actions = parser.add_subparsers(dest="operation", required=True)
    actions.add_parser("list", help="Show saved approvals.")
    for action, help_text in (("add", "Allow reviewed Python code to run with your permissions."), ("remove", "Revoke a saved approval.")):
        change = actions.add_parser(action, help=help_text, description=help_text)
        change.add_argument("source", help="Python file or installed entry point name.")
        change.add_argument("--entry-point", action="store_true", help="Use an installed smal.plugins entry point.")
    return parser


def _update(store: TrustStore, args: TrustArgs) -> str:
    assert args.source is not None
    path = None if args.entry_point else Path(args.source).expanduser().resolve()
    records = store.files if path else store.entry_points
    key = str(path) if path else args.source
    if args.operation == "remove":
        if records.pop(key, None) is None:
            raise ValueError(f"No saved approval for {key}")
        message = f"Removed approval for {key}"
    else:
        if path:
            if path.suffix != ".py" or not path.is_file():
                raise ValueError(f"Expected a Python file: {path}")
            records[key] = sha256(path.read_bytes()).hexdigest()
        else:
            records[key] = entry_identity(resolve_entry(key))
        message = f"Approved {key} ({records[key]})"
    store.save()
    return message


def _execute(runtime: Runtime, args: TrustArgs) -> Response[TrustResult]:
    try:
        store = TrustStore.read()
        if args.operation == "list":
            return Response[TrustResult](ok=True, data=TrustResult(message="Saved approvals", approvals=store))
        message = _update(store, args)
        if runtime.interactive:
            message += ". Changes apply on the next activation or reload. Session flags still apply."
        return Response[TrustResult](ok=True, data=TrustResult(message=message))
    except (OSError, ValueError, RuntimeError) as exc:
        return Response[TrustResult](ok=False, data=TrustResult(message="Trust operation failed"), diagnostics=(Diagnostic(message=str(exc)),))


TRUST = Command("trust", "core", "Manage persistent plugin and extension approvals.", _parser, TrustArgs, _execute)
