"""Language-independent contract for in-memory source generation."""

from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Protocol

from smal.core.ir import MachineIR


@dataclass(frozen=True, slots=True)
class GeneratedFile:
    """One text artifact relative to the caller's output directory."""

    path: Path
    content: str

    def __post_init__(self) -> None:
        """Reject empty, rooted and parent-traversing paths on either platform."""
        windows = PureWindowsPath(self.path)
        if not self.path.name or windows.anchor or ".." in windows.parts:
            raise ValueError(f"Expected a relative output file path, got {self.path!r}")


class Backend(Protocol):
    """A configured backend that consumes validated machine IR."""

    def generate(self, machine: MachineIR) -> tuple[GeneratedFile, ...]:
        """Return uniquely named files in deterministic order without writing them."""
        ...
