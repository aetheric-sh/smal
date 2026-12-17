"""State for a single invocation or interactive session."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from smal.core.registry import Registry
from smal.plugins.state_machines.validate import VALIDATE

if TYPE_CHECKING:
    from pathlib import Path

    from smal.core.render import Format


@dataclass
class Runtime:
    """Shared command context."""

    output_format: Format = "text"
    workspace: Path | None = None
    registry: Registry = field(default_factory=Registry)


def create_runtime(output_format: Format = "text") -> Runtime:
    """Register bundled commands for this session."""
    runtime = Runtime(output_format)
    runtime.registry.register(VALIDATE)
    return runtime
