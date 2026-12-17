"""Manage workspace manifests from the CLI and REPL."""

from __future__ import annotations

from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import cmd2
from pydantic import BaseModel

from smal.core.command import Command
from smal.core.render import Diagnostic, Response
from smal.core.resources import RESOURCE_KINDS
from smal.core.workspace import Resources, Settings, Workspace, find_workspace

if TYPE_CHECKING:
    from smal.core.context import Runtime


class WorkspaceArgs(BaseModel):
    """Arguments shared by the workspace operations."""

    operation: Literal["info", "validate", "init", "activate", "reload", "deactivate"]
    path: Path | None = None
    discover: bool = False
    strict: bool = False
    name: str | None = None
    interactive: bool = False


class WorkspaceInfo(BaseModel):
    """Active configuration and availability without device options."""

    name: str
    root: Path
    manifest: Path
    schema_version: int
    supported_smal_version: str
    smal_version: str
    compatible: bool
    settings: Settings
    active_machine: str | None
    resources: dict[str, int]
    plugins: list[str]
    trusted_plugins: list[str]
    loaded_plugins: list[str]
    targets: list[str]
    available_targets: list[str]
    commands: list[str]

    def __str__(self) -> str:
        """Render configuration alongside session state."""
        lines = [
            f"Name: {self.name}",
            f"Root: {self.root}",
            f"Manifest: {self.manifest} (schema {self.schema_version})",
            f"SMAL: {self.smal_version} (requires {self.supported_smal_version})",
            f"Default format: {self.settings.format}",
            f"Default machine: {self.settings.machine or 'none'}",
            f"Active machine: {self.active_machine or 'none'}",
            "Resources: " + ", ".join(f"{count} {kind}" for kind, count in self.resources.items()),
        ]
        for label, policy in (("Rules", self.settings.rules), ("Corrections", self.settings.corrections)):
            overrides = [f"{name}={value}" for name, value in policy.overrides.items()]
            lines.append(f"{label}: " + ", ".join([policy.default, *overrides]))
        for label, names in (
            ("Plugins", self.plugins),
            ("Trusted plugins", self.trusted_plugins),
            ("Loaded plugins", self.loaded_plugins),
            ("Targets", self.targets),
            ("Available targets", self.available_targets),
            ("Declared commands", self.commands),
        ):
            lines.append(f"{label}: {', '.join(names) or 'none'}")
        return "\n".join(lines)


class Status(BaseModel):
    """Summary of a management operation."""

    message: str
    manifest: Path | None = None

    def __str__(self) -> str:
        """Include the selected path when known."""
        return f"{self.message}: {self.manifest}" if self.manifest else self.message


def _parser() -> cmd2.Cmd2ArgumentParser:
    parser = cmd2.Cmd2ArgumentParser()
    actions = parser.add_subparsers(dest="operation", required=True)
    actions.add_parser("info", help="Show active workspace settings and resources.")
    activate = actions.add_parser("activate", help="Switch the REPL to a workspace.")
    activate.add_argument("path", type=Path, help="Manifest or directory.")
    actions.add_parser("reload", help="Rebuild the active REPL workspace from disk.")
    actions.add_parser("deactivate", help="Return the REPL to standalone mode.")
    validate = actions.add_parser("validate", help="Check a workspace without switching sessions.")
    validate.add_argument("path", type=Path, nargs="?", help="Manifest or directory. Defaults to the current workspace.")
    validate.add_argument("--strict", action="store_true", help="Fail on warnings.")
    init = actions.add_parser("init", help="Create a new workspace manifest.")
    init.add_argument("name", nargs="?", help="Defaults to the directory name.")
    init.add_argument("--path", type=Path, default=Path(), help="Destination directory.")
    init.add_argument("--interactive", action="store_true", help="Prompt for a workspace name.")
    return parser


def _info(runtime: Runtime) -> Response:
    ws = runtime.manifest
    path = runtime.workspace
    if ws is None or path is None:
        return Response(ok=True, data=Status(message="No active workspace."))
    installed = version("smal-lang")
    data = WorkspaceInfo(
        name=ws.name,
        root=path.parent,
        manifest=path,
        schema_version=ws.schema_version,
        supported_smal_version=ws.supported_smal_version,
        smal_version=installed,
        compatible=ws.supports_smal_version(installed),
        settings=ws.settings,
        active_machine=runtime.active_machine.name if runtime.active_machine else None,
        resources={kind: len(getattr(runtime.resources, kind)) for kind in RESOURCE_KINDS},
        plugins=list(ws.plugins),
        trusted_plugins=sorted(runtime.approved_plugins),
        loaded_plugins=sorted(runtime.loaded_plugins),
        targets=list(ws.targets),
        available_targets=list(runtime.targets),
        commands=list(ws.commands),
    )
    return Response(ok=True, data=data)


def _init(args: WorkspaceArgs) -> Response:
    root = (args.path or Path.cwd()).resolve()
    name = root.name if args.name is None else args.name.strip()
    if args.interactive:
        name = input(f"Workspace name [{name}]: ").strip() or name
    if not name or name in {".", ".."} or any(char in name for char in "/\\:\0"):
        raise ValueError("Expected a workspace name without path components.")
    ws = Workspace(
        schema=1,
        name=name,
        supported_smal_version=f">={version('smal-lang')}",
        resources=Resources(machines=["**/*.smal"], scripts=["**/*.smalscr"], templates=["**/*.j2"]),
    )
    content = ws.to_yaml()
    root.mkdir(parents=True, exist_ok=True)
    existing = next(root.glob("*.smalws"), None)
    if existing:
        raise ValueError(f"Workspace already exists at {existing}")
    path = root / f"{name}.smalws"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content)
    return Response(ok=True, data=Status(message="Created workspace", manifest=path))


def _validate(runtime: Runtime, args: WorkspaceArgs) -> Response:
    from smal.core.context import create_runtime

    path = find_workspace(args.path) if args.path is not None or args.discover else runtime.workspace
    if path is None:
        raise ValueError("No active workspace. Specify a .smalws file or directory.")
    checked = create_runtime(workspace=path, strict_manifest=True, trusted_files=runtime.trusted_files, trusted_entry_points=runtime.trusted_entry_points)
    findings = [Diagnostic(message=warning, severity="warning") for warning in checked.warnings]
    findings.extend(Diagnostic(message=error) for error in checked.command_errors)
    ok = not any(args.strict or item.severity == "error" for item in findings)
    message = "Workspace valid" if ok else "Workspace validation failed"
    return Response(ok=ok, data=Status(message=message, manifest=path), diagnostics=tuple(findings))


def _switch(runtime: Runtime, args: WorkspaceArgs) -> Response:
    from smal.core.context import create_runtime

    if runtime.replace_runtime is None:
        raise ValueError("Workspace changes require a REPL session. Start one with smal --workspace PATH repl.")
    if runtime.active_connection is not None:
        raise ValueError("Disconnect from the device before changing workspaces.")
    if args.operation == "activate":
        path = find_workspace(args.path)
    elif runtime.workspace is None:
        raise ValueError("No active workspace.")
    elif args.operation == "reload":
        path = runtime.workspace
    else:
        path = None

    candidate = create_runtime(
        runtime.format_override,
        workspace=path,
        trusted_files=runtime.trusted_files,
        trusted_entry_points=runtime.trusted_entry_points,
    )
    runtime.replace_runtime(candidate)
    message = {"activate": "Activated workspace", "reload": "Reloaded workspace", "deactivate": "Deactivated workspace"}[args.operation]
    return Response(
        ok=True,
        data=Status(message=message, manifest=path or runtime.workspace),
        diagnostics=tuple(Diagnostic(message=warning, severity="warning") for warning in candidate.warnings),
    )


def _execute(runtime: Runtime, args: WorkspaceArgs) -> Response:
    try:
        if args.operation == "info":
            return _info(runtime)
        if args.operation == "init":
            return _init(args)
        if args.operation == "validate":
            return _validate(runtime, args)
        return _switch(runtime, args)
    except (OSError, ValueError, EOFError, RuntimeError) as exc:
        return Response(ok=False, data=Status(message=f"Workspace {args.operation} failed"), diagnostics=(Diagnostic(message=str(exc) or "Input ended."),))


WORKSPACE = Command("workspace", "core", "Inspect, validate, or initialize a workspace.", _parser, WorkspaceArgs, _execute)
