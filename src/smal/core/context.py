"""State for a single invocation or interactive session."""

from __future__ import annotations

import sys
from contextlib import contextmanager, redirect_stdout
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any

from smal.core.command_registry import CommandRegistry
from smal.core.commands.catalog import COMMANDS
from smal.core.commands.resources import RESOURCES
from smal.core.commands.trust import TRUST
from smal.core.commands.workspace import WORKSPACE
from smal.core.resources import ResourceIndex
from smal.core.trust import TrustStore
from smal.core.workspace import Workspace
from smal.core.workspace_commands import register_workspace_commands
from smal.plugins import PluginRegistry
from smal.plugins.bundled import devices, state_machines
from smal.plugins.capabilities.device import DeviceTarget
from smal.plugins.discovery import discover_plugins, load_plugins
from smal.schemas.machine import Machine
from smal.utilities.analysis import MachineChecks

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from smal.core.render import Format
    from smal.plugins import ConnectedDevice


@dataclass
class Runtime:
    """Shared command context."""

    output_format: Format = "text"
    workspace: Path | None = None
    commands: CommandRegistry = field(default_factory=CommandRegistry)
    command_origins: dict[str, str] = field(default_factory=dict, init=False)
    command_errors: list[str] = field(default_factory=list, init=False)
    plugins: PluginRegistry = field(init=False)
    resources: ResourceIndex = field(default_factory=ResourceIndex, init=False)
    targets: dict[str, DeviceTarget] = field(default_factory=dict, init=False)
    active_connection: ConnectedDevice | None = field(default=None, init=False)
    active_target: str | None = field(default=None, init=False)
    active_machine: Machine | None = None
    manifest: Workspace | None = field(default=None, init=False)
    interactive: bool = False
    format_override: Format | None = None
    replace_runtime: Callable[[Runtime], None] | None = field(default=None, repr=False, compare=False)
    trusted_files: frozenset[Path] = frozenset()
    trusted_entry_points: frozenset[str] = frozenset()
    approvals: TrustStore = field(default_factory=TrustStore, init=False)
    approved_plugins: set[str] = field(default_factory=set, init=False)
    loaded_plugins: set[str] = field(default_factory=set, init=False)
    warnings: list[str] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        """Share command lookup with registered plugins."""
        self.plugins = PluginRegistry(self.commands)

    def machine_checks(self, *, inherit: bool = True) -> MachineChecks:
        """Resolve workspace policy for this operation using current preferences."""
        return MachineChecks.resolve(self.manifest.settings if self.manifest else None, inherit=inherit)

    def load_machine(self, path: Path | str, *, inherit: bool = True) -> Machine:
        """Load a machine with the same policy across all command paths."""
        return Machine.from_file(path, checks=self.machine_checks(inherit=inherit))

    def cached_machine(self, machine: Machine, source: Path | None) -> Machine:
        """Reapply workspace policy without modifying a shared cached model."""
        if self.manifest is None:
            return machine
        if source is not None and source.is_file():
            return self.load_machine(source)
        return machine.model_copy(deep=True).analyze(checks=self.machine_checks())

    def connect(self, name: str, **options: Any) -> ConnectedDevice:
        """Keep a single live connection until disconnect succeeds."""
        if self.active_connection is not None:
            raise RuntimeError("Already connected. Disconnect before switching targets.")
        if name not in self.targets:
            raise ValueError(f"Workspace target {name!r} is unavailable.")
        self.active_connection = self.targets[name].connect(**options)
        self.active_target = name
        return self.active_connection

    def disconnect(self, **options: Any) -> None:
        """Keep the connection available for retry if the driver reports failure."""
        if self.active_connection is None:
            raise RuntimeError("No active device connection.")
        if not self.active_connection.disconnect(**options):
            raise RuntimeError("Device disconnect failed.")
        self.active_connection = None
        self.active_target = None

    @contextmanager
    def connection(self, target: str | None) -> Generator[ConnectedDevice, None, None]:
        """Borrow a matching active device or open a temporary connection for one operation."""
        if self.active_connection is not None:
            if target is not None and target != self.active_target:
                raise RuntimeError("Disconnect before switching targets.")
            yield self.active_connection
            return
        if target is None:
            raise ValueError("No active device connection. Specify --target or connect to a device first.")
        device = self.connect(target)
        try:
            yield device
        finally:
            self.disconnect()


def create_runtime(
    output_format: Format | None = None,
    *,
    workspace: Path | None = None,
    trusted_files: frozenset[Path] = frozenset(),
    trusted_entry_points: frozenset[str] = frozenset(),
    strict_manifest: bool = False,
) -> Runtime:
    """Register bundled commands and any explicitly selected workspace providers."""
    runtime = Runtime(output_format or "text", workspace, format_override=output_format)
    runtime.trusted_files = frozenset(path.resolve() for path in trusted_files)
    runtime.trusted_entry_points = trusted_entry_points
    runtime.commands.register_many((RESOURCES, WORKSPACE, COMMANDS, TRUST))
    runtime.plugins.register(state_machines.get_plugin())
    runtime.plugins.register(devices.get_plugin())
    if workspace is not None:
        if strict_manifest:
            manifest, warnings = Workspace.from_file(workspace), []
        else:
            manifest, warnings = Workspace.read_for_startup(workspace)
        installed = version("smal-lang")
        if not manifest.supports_smal_version(installed):
            raise ValueError(f"Cannot activate {manifest.name} ({workspace}). Running SMAL {installed}. Required range is {manifest.supported_smal_version}.")
        runtime.output_format = output_format or manifest.settings.format
        runtime.warnings.extend(warnings)
        runtime.manifest = manifest
        runtime.resources = ResourceIndex.discover(workspace.parent, manifest.resources, runtime.warnings)
        if manifest.settings.machine:
            default = manifest.settings.machine
            path = runtime.resources.machines.get(Path(default).as_posix())
            if path is None:
                runtime.warnings.append(f"Default machine {default!r} is not a discovered machine")
            else:
                try:
                    with redirect_stdout(sys.stderr):
                        runtime.active_machine = runtime.load_machine(path)
                except Exception as exc:  # noqa: BLE001 - Keep other resources available when the default is invalid.
                    runtime.warnings.append(f"Cannot load default machine {default!r}: {exc}")
        try:
            runtime.approvals = TrustStore.read()
        except (OSError, ValueError) as exc:
            runtime.warnings.append(f"Ignoring unreadable trust store: {exc}")
        candidates = discover_plugins(manifest, workspace.parent, runtime.warnings)
        runtime.loaded_plugins = load_plugins(
            candidates,
            runtime.plugins,
            runtime.warnings,
            store=runtime.approvals,
            approved=runtime.approved_plugins,
            trusted_files=runtime.trusted_files,
            trusted_entry_points=trusted_entry_points,
        )
        for name, target in manifest.targets.items():
            driver = runtime.plugins.device_driver(target.plugin) if target.plugin in runtime.loaded_plugins else None
            if driver is None:
                runtime.warnings.append(f"Target {name!r}: device plugin {target.plugin!r} is unavailable")
                continue
            try:
                with redirect_stdout(sys.stderr):
                    driver.options_model.model_validate(target.options)
            except (Exception, SystemExit) as exc:  # noqa: BLE001 - Isolate provider-defined validation failures.
                runtime.warnings.append(f"Target {name!r} ({target.plugin}): {exc}")
                continue
            runtime.targets[name] = DeviceTarget(target.plugin, driver, target.options)
        register_workspace_commands(runtime)
        if not strict_manifest:
            runtime.warnings.extend(runtime.command_errors)
    return runtime
