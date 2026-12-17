"""Public contract for bundled and external SMAL plugin providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Final, Protocol, runtime_checkable

from packaging.version import Version
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints, field_validator

from smal.core.command import Command

PLUGIN_API_VERSION: Final = 1
_IDENTIFIER = r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]*$"
_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class PluginMetadata(BaseModel):
    """Stable provider identity, release version and required SMAL plugin API."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=_IDENTIFIER)
    name: _Text
    version: _Text
    api_version: StrictInt = Field(gt=0)
    description: str = ""

    @field_validator("version")
    @classmethod
    def _valid_version(cls, value: str) -> str:
        Version(value)
        return value

    def check_compatibility(self) -> None:
        """Raise if the provider targets a different plugin API."""
        if self.api_version != PLUGIN_API_VERSION:
            raise ValueError(f"Plugin {self.id!r} requires API {self.api_version}, but SMAL supports API {PLUGIN_API_VERSION}")


@runtime_checkable
class Capability(Protocol):
    """A named implementation of a specialized SMAL contract."""

    @property
    def capability_id(self) -> str:
        """Identify the capability type within a provider, for example 'device'."""
        ...


@dataclass(frozen=True, slots=True)
class Plugin:
    """In-memory contributions returned by a plugin factory before registration."""

    metadata: PluginMetadata
    commands: tuple[Command, ...] = ()
    capabilities: tuple[Capability, ...] = ()

    def __post_init__(self) -> None:
        """Validate the provider before publishing any of its contributions."""
        if not isinstance(self.metadata, PluginMetadata):
            raise TypeError("Expected PluginMetadata")
        if not isinstance(self.commands, tuple) or not isinstance(self.capabilities, tuple):
            raise TypeError("Plugin commands and capabilities must be tuples")
        self.metadata.check_compatibility()
        if not self.commands and not self.capabilities:
            raise ValueError("A plugin must provide at least one command or capability")

        names: set[str] = set()
        for command in self.commands:
            if not isinstance(command, Command):
                raise TypeError("Expected a Command contribution")
            if command.provider != self.metadata.id:
                raise ValueError(f"Command {command.name!r} belongs to {command.provider!r}, expected {self.metadata.id!r}")
            for name in (command.name, *command.aliases):
                if not isinstance(name, str) or not name or any(char.isspace() for char in name):
                    raise ValueError(f"Invalid command name or alias {name!r}")
                if name in names:
                    raise ValueError(f"Duplicate command name or alias {name!r}")
                names.add(name)

        capability_ids: set[str] = set()
        for capability in self.capabilities:
            if not isinstance(capability, Capability):
                raise TypeError("Expected a Capability contribution")
            key = capability.capability_id
            if not isinstance(key, str) or not key.strip():
                raise ValueError("A capability must have a nonempty capability_id")
            if key in capability_ids:
                raise ValueError(f"Duplicate capability {key!r}")
            capability_ids.add(key)


class PluginFactory(Protocol):
    """A plugin module exports a get_plugin function matching this signature."""

    def __call__(self) -> Plugin:
        """Describe contributions without opening devices or changing runtime state."""
        ...
