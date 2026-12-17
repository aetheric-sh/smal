"""State for a single invocation or interactive session."""

from __future__ import annotations

import sys
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from importlib.metadata import version
from typing import TYPE_CHECKING, Any

from smal.core.registry import Registry
from smal.core.workspace import Workspace
from smal.plugins import PluginRegistry, connect_device
from smal.plugins.bundled import state_machines
from smal.plugins.discovery import discover_plugins, load_plugins

if TYPE_CHECKING:
    from pathlib import Path

    from smal.core.render import Format
    from smal.plugins import ConnectedDevice, DeviceDriver


@dataclass(frozen=True)
class DeviceTarget:
    """A named provider binding with independently validated connection options."""

    plugin: str
    driver: DeviceDriver
    options: dict[str, Any] = field(repr=False)

    def connect(self, **overrides: Any) -> ConnectedDevice:
        """Validate per-connection overrides without changing workspace settings."""
        return connect_device(self.driver, {**self.options, **overrides})


@dataclass
class Runtime:
    """Shared command context."""

    output_format: Format = "text"
    workspace: Path | None = None
    registry: Registry = field(default_factory=Registry)
    plugins: PluginRegistry = field(init=False)
    targets: dict[str, DeviceTarget] = field(default_factory=dict, init=False)
    warnings: list[str] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        """Share command lookup with registered plugins."""
        self.plugins = PluginRegistry(self.registry)


def create_runtime(
    output_format: Format | None = None,
    *,
    workspace: Path | None = None,
    trusted_files: frozenset[Path] = frozenset(),
    trusted_entry_points: frozenset[str] = frozenset(),
) -> Runtime:
    """Register bundled commands and any explicitly selected workspace providers."""
    runtime = Runtime(output_format or "text", workspace)
    runtime.plugins.register(state_machines.get_plugin())
    if workspace is not None:
        manifest, warnings = Workspace.read_for_startup(workspace)
        installed = version("smal-lang")
        if not manifest.supports_smal_version(installed):
            raise ValueError(f"Cannot activate {manifest.name} ({workspace}). Running SMAL {installed}. Required range is {manifest.supported_smal_version}.")
        runtime.output_format = output_format or manifest.settings.format
        runtime.warnings.extend(warnings)
        candidates = discover_plugins(manifest, workspace.parent, runtime.warnings)
        loaded = load_plugins(
            candidates,
            runtime.plugins,
            runtime.warnings,
            trusted_files=frozenset(path.resolve() for path in trusted_files),
            trusted_entry_points=trusted_entry_points,
        )
        for name, target in manifest.targets.items():
            driver = runtime.plugins.device_driver(target.plugin) if target.plugin in loaded else None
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
    return runtime
