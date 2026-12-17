"""Plugin registration and capability lookup for one SMAL runtime."""

from __future__ import annotations

from typing import TYPE_CHECKING

from smal.plugins.capabilities.device import DEVICE_CAPABILITY, DeviceDriver, validate_driver
from smal.plugins.contract import Plugin

if TYPE_CHECKING:
    from smal.core.command_registry import CommandRegistry
    from smal.plugins.contract import Capability


class PluginRegistry:
    """Publish validated providers into a shared command namespace."""

    def __init__(self, commands: CommandRegistry) -> None:
        """Bind this registry to the runtime's command registry."""
        self._commands = commands
        self._plugins: dict[str, Plugin] = {}
        self._aliases: dict[str, str] = {}

    def register(self, plugin: Plugin, *, alias: str | None = None) -> None:
        """Publish one provider and its optional workspace alias as a unit."""
        if not isinstance(plugin, Plugin):
            raise TypeError("Expected a Plugin descriptor")
        provider = plugin.metadata.id
        if alias is not None and (not isinstance(alias, str) or not alias.strip() or alias != alias.strip()):
            raise ValueError(f"Invalid plugin alias {alias!r}")
        for key in (provider, alias):
            if key is not None and (existing := self.resolve(key)) is not None:
                raise ValueError(f"Plugin name {key!r} from {provider!r} already registered by {existing.metadata.id!r}")

        for capability in plugin.capabilities:
            if capability.capability_id == DEVICE_CAPABILITY:
                validate_driver(capability)
        self._commands.register_many(plugin.commands)
        self._plugins[provider] = plugin
        if alias is not None and alias != provider:
            self._aliases[alias] = provider

    def resolve(self, name: str) -> Plugin | None:
        """Look up a provider by stable ID or workspace alias."""
        return self._plugins.get(self._aliases.get(name, name))

    def plugins(self) -> list[Plugin]:
        """List each provider once in registration order."""
        return list(self._plugins.values())

    def capability(self, name: str, capability_id: str) -> Capability | None:
        """Resolve a capability on the requested provider without falling back to another."""
        plugin = self.resolve(name)
        if plugin is None:
            return None
        return next((item for item in plugin.capabilities if item.capability_id == capability_id), None)

    def device_driver(self, name: str) -> DeviceDriver | None:
        """Look up the device driver of a specific provider or workspace alias."""
        driver = self.capability(name, DEVICE_CAPABILITY)
        return validate_driver(driver) if driver is not None else None

    def providers(self, capability_id: str) -> list[Plugin]:
        """List all providers of a capability in registration order."""
        return [plugin for name, plugin in self._plugins.items() if self.capability(name, capability_id) is not None]
