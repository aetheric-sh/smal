"""Shared target and device operations."""

from __future__ import annotations

from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import cmd2
from pydantic import BaseModel, Field, JsonValue, field_validator
from pydantic_core import to_jsonable_python

from smal.core.arguments import parse_key_value
from smal.core.command import Command
from smal.core.render import Diagnostic, Response
from smal.plugins import DebugDevice, MessagingDevice, Plugin, PluginMetadata
from smal.schemas.debug import SMALDebugEntry

if TYPE_CHECKING:
    from smal.core.context import Runtime
    from smal.schemas.machine import Machine


class DeviceArgs(BaseModel):
    """Parsed device operation, including optional per-operation parameters."""

    operation: Literal["list", "info", "connect", "disconnect", "send", "run", "cinfo"]
    target: str | None = None
    machine: str | None = None
    content: str = ""
    param: list[tuple[str, Any]] = Field(default_factory=list)


class DeviceResult(BaseModel):
    """Display text alongside machine-readable operation data."""

    text: str = Field(exclude=True)
    target: str | None = None
    value: JsonValue = None

    @field_validator("value", mode="before")
    @classmethod
    def _json_value(cls, value: Any) -> JsonValue:
        return to_jsonable_python(value, bytes_mode="base64")

    def __str__(self) -> str:
        """Return the response for a text terminal."""
        return self.text


def add_operation_args(parser: cmd2.Cmd2ArgumentParser, operation: str) -> None:
    """Use the same options for cmd2 subcommands and one-shot commands."""
    parser.set_defaults(operation=operation)
    if operation in ("send", "run", "cinfo"):
        parser.add_argument("--target", help="Use a named workspace target for this operation.")
    if operation == "send":
        parser.add_argument("content", help="Message to send.")
    if operation == "run":
        parser.add_argument("--machine", help="Machine name or path to its .smal definition.")
    if operation != "cinfo":
        parser.add_argument("-p", "--param", action="append", default=[], type=parse_key_value, help="Repeatable key=value parameter.")


def _parser(name: str) -> cmd2.Cmd2ArgumentParser:
    parser = cmd2.Cmd2ArgumentParser()
    if name == "targets":
        sub = parser.add_subparsers(dest="operation", required=True)
        sub.add_parser("list", help="List available workspace targets.")
        sub.add_parser("info", help="Show a target's provider.").add_argument("target")
    elif name in ("msg", "debug"):
        action = "send" if name == "msg" else "run"
        add_operation_args(parser.add_subparsers(required=True).add_parser(action), action)
    else:
        if name == "connect":
            parser.add_argument("target")
        add_operation_args(parser, name)
    return parser


def _machine(runtime: Runtime, requested: str | None) -> Machine:
    if runtime.active_machine and requested in (None, runtime.active_machine.name):
        return runtime.active_machine
    if requested and Path(requested).is_file():
        return runtime.load_machine(requested)
    if requested:
        path = runtime.resources.machine_path(requested)
        if path is not None:
            return runtime.load_machine(path)
    raise ValueError("Load a machine or specify --machine with a known machine name or file.")


def _operate(runtime: Runtime, args: DeviceArgs) -> DeviceResult:
    op, target = args.operation, args.target
    params = dict(args.param)
    if op == "list":
        targets = {key: binding.plugin for key, binding in runtime.targets.items()}
        text = "\n".join(f"{key} ({provider})" for key, provider in targets.items())
        return DeviceResult(text=text or "No workspace targets available.", value=targets)
    if op == "info":
        if target is None or target not in runtime.targets:
            raise ValueError(f"Workspace target {target!r} is unavailable.")
        provider = runtime.targets[target].plugin
        return DeviceResult(text=f"{target} ({provider})", target=target, value={"plugin": provider})
    if op in ("connect", "disconnect") and not runtime.interactive:
        raise ValueError(f"{op} requires a REPL session. Use --target on a one-shot device operation.")
    if op == "connect":
        if target is None:
            raise ValueError("Specify a workspace target.")
        device = runtime.connect(target, **params)
        try:
            name = device.get_name()
        except Exception:
            runtime.disconnect()
            raise
        return DeviceResult(text=f"Connected to device: {name}", target=target, value=name)
    if op == "disconnect":
        name = runtime.active_target
        runtime.disconnect(**params)
        return DeviceResult(text="Disconnected.", target=name)
    machine = _machine(runtime, args.machine) if op == "run" else None
    with runtime.connection(target) as device:
        name = runtime.active_target
        if op == "cinfo":
            details = {"name": device.get_name(), "details": device.get_connection_details()}
            return DeviceResult(text=f"{details['name']}: {details['details']}", target=name, value=details)
        if op == "send":
            if not isinstance(device, MessagingDevice):
                raise TypeError("This device does not support messaging.")
            reply = device.send(args.content, **params)
            return DeviceResult(text=str(reply) if reply is not None else "Sent.", target=name, value=reply)
        if not isinstance(device, DebugDevice) or machine is None:
            raise TypeError("This device does not support debug harvesting.")
        raw = device.harvest(machine.name, **params)
        entries = SMALDebugEntry.deserialize_entries_from_bytes(bytearray(raw))
        records = [dict(entry.model_dump(mode="json"), description=entry.payload.display(machine)) for entry in entries]
        text = "\n".join(f"{row['timestamp_ms']} ms  {row['description']}" for row in records)
        return DeviceResult(text=text or "No debug entries.", target=name, value={"machine": machine.name, "entries": records})


def execute(runtime: Runtime, args: DeviceArgs) -> Response[DeviceResult]:
    """Report driver failures without terminating an interactive session."""
    try:
        return Response[DeviceResult](ok=True, data=_operate(runtime, args))
    except Exception as exc:  # noqa: BLE001 - Provider failures become structured diagnostics.
        return Response[DeviceResult](
            ok=False, data=DeviceResult(text="Device operation failed.", target=args.target), diagnostics=(Diagnostic(message=str(exc)),)
        )


def get_plugin() -> Plugin:
    """Expose common operations independently of installed hardware providers."""
    descriptions = {
        "targets": "List or inspect workspace targets.",
        "connect": "Connect to a workspace target in the REPL.",
        "disconnect": "Close the active REPL connection.",
        "cinfo": "Inspect a device connection.",
        "msg": "Send a device message.",
        "debug": "Harvest device debug records.",
    }
    return Plugin(
        metadata=PluginMetadata(id="devices", name="Devices", version=version("smal-lang"), api_version=1),
        commands=tuple(Command(name, "devices", description, partial(_parser, name), DeviceArgs, execute) for name, description in descriptions.items()),
    )
