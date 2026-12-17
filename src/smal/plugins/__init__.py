"""Public API for SMAL plugin authors."""

from smal.plugins.contract import PLUGIN_API_VERSION, Capability, Plugin, PluginFactory, PluginMetadata
from smal.plugins.registry import PluginRegistry

__all__ = ["PLUGIN_API_VERSION", "Capability", "Plugin", "PluginFactory", "PluginMetadata", "PluginRegistry"]
