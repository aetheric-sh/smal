"""State for a single invocation or interactive session."""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import version
from typing import TYPE_CHECKING

from smal.core.registry import Registry
from smal.core.workspace import Workspace
from smal.plugins import PluginRegistry, state_machines
from smal.plugins.discovery import discover_plugins, load_plugins

if TYPE_CHECKING:
    from pathlib import Path

    from smal.core.render import Format


@dataclass
class Runtime:
    """Shared command context."""

    output_format: Format = "text"
    workspace: Path | None = None
    registry: Registry = field(default_factory=Registry)
    plugins: PluginRegistry = field(init=False)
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
        load_plugins(
            candidates,
            runtime.plugins,
            runtime.warnings,
            trusted_files=frozenset(path.resolve() for path in trusted_files),
            trusted_entry_points=trusted_entry_points,
        )
    return runtime
