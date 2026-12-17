"""Runtime-local command lookup."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from smal.core.command import Command


class CommandRegistry:
    """Keep canonical names and aliases in a single namespace."""

    def __init__(self) -> None:
        """Start with no commands."""
        self._names: dict[str, Command] = {}

    def register(self, command: Command) -> None:
        """Check all names before publishing any of them."""
        self.register_many((command,))

    def register_many(self, commands: Iterable[Command]) -> None:
        """Stage a batch so a conflict leaves the published commands unchanged."""
        pending: dict[str, Command] = {}
        for command in commands:
            for name in (command.name, *command.aliases):
                existing = pending.get(name) or self.resolve(name)
                if existing is not None:
                    raise ValueError(f"{name!r} from {command.provider} already registered by {existing.provider}")
                pending[name] = command
        self._names.update(pending)

    def resolve(self, name: str) -> Command | None:
        """Look up either spelling."""
        return self._names.get(name)

    def commands(self) -> list[Command]:
        """List each command once in registration order."""
        return [cmd for name, cmd in self._names.items() if name == cmd.name]
