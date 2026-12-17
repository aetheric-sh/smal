"""Public API for SMAL plugin authors."""

from smal.plugins.contract import PLUGIN_API_VERSION, Capability, Plugin, PluginFactory, PluginMetadata
from smal.plugins.capabilities.device import DEVICE_CAPABILITY, ConnectedDevice, DebugDevice, DeviceDriver, DeviceMessage, MessagingDevice, connect_device
from smal.plugins.registry import PluginRegistry

__all__ = [
    "DEVICE_CAPABILITY",
    "PLUGIN_API_VERSION",
    "Capability",
    "ConnectedDevice",
    "DebugDevice",
    "DeviceDriver",
    "DeviceMessage",
    "MessagingDevice",
    "Plugin",
    "PluginFactory",
    "PluginMetadata",
    "PluginRegistry",
    "connect_device",
]
