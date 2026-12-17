"""State for a single invocation or interactive session."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from smal.core.registry import Registry
from smal.plugins import PluginRegistry, state_machines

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

    def __post_init__(self) -> None:
        """Share command lookup with registered plugins."""
        self.plugins = PluginRegistry(self.registry)


def create_runtime(output_format: Format = "text") -> Runtime:
    """Register bundled commands for this session."""
    runtime = Runtime(output_format)
    runtime.plugins.register(state_machines.get_plugin())
    return runtime
