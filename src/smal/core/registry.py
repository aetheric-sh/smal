"""Runtime-local command lookup."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from smal.core.command import Command


class Registry:
    """Keep canonical names and aliases in a single namespace."""

    def __init__(self) -> None:
        """Start with no commands."""
        self._names: dict[str, Command] = {}

    def register(self, command: Command) -> None:
        """Check all names before publishing any of them."""
        names = (command.name, *command.aliases)
        if len(set(names)) != len(names):
            raise ValueError(f"{command.provider} repeats a name in {names}")
        for name in names:
            if existing := self.resolve(name):
                raise ValueError(f"{name!r} from {command.provider} already registered by {existing.provider}")
        self._names.update(dict.fromkeys(names, command))

    def resolve(self, name: str) -> Command | None:
        """Look up either spelling."""
        return self._names.get(name)

    def commands(self) -> list[Command]:
        """List each command once in registration order."""
        return [cmd for name, cmd in self._names.items() if name == cmd.name]
