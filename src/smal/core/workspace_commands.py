"""Publish independent workspace declarations after plugin discovery."""

from __future__ import annotations

import sys
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING

import cmd2
from pydantic import BaseModel

from smal.core.command import Command
from smal.core.workspace import Extension, Invocation
from smal.plugins.discovery import check_command_name, load_module

if TYPE_CHECKING:
    from smal.core.context import Runtime
    from smal.core.render import Response


class NoArgs(BaseModel):
    """Predefined invocations accept no additional tokens."""


def _invocation(name: str, target: Command, declaration: Invocation, root: Path) -> Command:
    if target.provider == "core":
        raise ValueError("Only bundled and plugin commands can be predefined")
    output = StringIO()
    try:
        with redirect_stderr(output), redirect_stdout(output):
            parsed = target.parser().parse_args(declaration.args)
    except SystemExit as exc:
        raise ValueError(f"Invalid arguments for {target.name}: {output.getvalue().strip()}") from exc
    for key, value in vars(parsed).items():
        if isinstance(value, Path):
            setattr(parsed, key, root / value)
        elif target.provider in {"devices", "state_machines"} and key == "machine" and value and (value.endswith(".smal") or (root / value).is_file()):
            setattr(parsed, key, str(root / value))
        elif isinstance(value, list):
            setattr(parsed, key, [root / item if isinstance(item, Path) else item for item in value])
    target.inputs.model_validate(vars(parsed))

    def invoke(runtime: Runtime, _args: NoArgs) -> Response:
        return target.execute(runtime, parsed)

    return Command(name, "workspace", f"Run {target.name} with predefined arguments.", cmd2.Cmd2ArgumentParser, NoArgs, invoke)


def _extension(runtime: Runtime, name: str, root: Path, declaration: Extension) -> None:
    path = (root / declaration.path).resolve()
    if not path.is_relative_to(root) or path.suffix != ".py" or not path.is_file():
        raise ValueError(f"Expected a Python file inside the workspace: {declaration.path}")
    content = runtime.approvals.reviewed_bytes(path, runtime.trusted_files)
    with load_module(path, content) as module:
        command = module.get_command()
        if not isinstance(command, Command) or command.name != name:
            raise ValueError(f"get_command() must return a Command named {name!r}")
        for alias in command.aliases:
            check_command_name(alias)
        if not isinstance(command.parser(), cmd2.Cmd2ArgumentParser) or not callable(command.handler) or not issubclass(command.inputs, BaseModel):
            raise TypeError("Invalid command parser, inputs or handler")
        runtime.commands.register(replace(command, provider="workspace"))
    runtime.command_origins[name] = f"extension {declaration.path}"


def register_workspace_commands(runtime: Runtime) -> None:
    """Resolve fixed targets against the pre-workspace registry, preventing chains."""
    assert runtime.manifest is not None
    assert runtime.workspace is not None
    root = runtime.workspace.parent.resolve()
    declarations = runtime.manifest.commands
    targets = {item.run: runtime.commands.resolve(item.run) for item in declarations.values() if isinstance(item, Invocation)}
    for name, item in declarations.items():
        try:
            with redirect_stdout(sys.stderr):
                errors = []
                if runtime.commands.resolve(name):
                    errors.append("Command is already registered")
                if isinstance(item, Invocation) and targets[item.run] is None:
                    errors.append(f"References unknown command {item.run!r}")
                if errors:
                    runtime.command_errors.extend(f"Command {name!r}: {error}" for error in errors)
                    continue
                check_command_name(name)
                if isinstance(item, Extension):
                    _extension(runtime, name, root, item)
                else:
                    target = targets[item.run]
                    assert target is not None
                    runtime.commands.register(_invocation(name, target, item, root))
                    runtime.command_origins[name] = f"workspace invocation of {item.run}"
        except PermissionError as exc:
            runtime.warnings.append(f"Command {name!r}: {exc}")
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - Isolate invalid declarations and extension factories.
            runtime.command_errors.append(f"Command {name!r}: {exc}")
