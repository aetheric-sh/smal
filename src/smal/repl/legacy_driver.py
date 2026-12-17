"""Expose trusted legacy target modules as device providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict

from smal.plugins.capabilities.device import DEVICE_CAPABILITY, ConnectedDevice
from smal.plugins.contract import Plugin, PluginMetadata

if TYPE_CHECKING:
    from types import ModuleType

    from smal.plugins.capabilities.device import DeviceMessage
    from smal.repl.target_api import ConnectFn, HarvestFn, SendMsgFn


class LegacyOptions(BaseModel):
    """Legacy connect functions accept module-specific keyword arguments."""

    model_config = ConfigDict(extra="allow")


@dataclass
class LegacyConnection:
    """Keep the original device and its module hooks together."""

    device: ConnectedDevice
    harvest_fn: HarvestFn

    def get_name(self) -> str:
        """Read the device's name."""
        return self.device.get_name()

    def get_connection_details(self) -> dict[str, Any] | None:
        """Read the original connection details."""
        return self.device.get_connection_details()

    def disconnect(self, **kwargs: object) -> bool:
        """Close the original connection."""
        return self.device.disconnect(**kwargs)

    def harvest(self, machine: str, **kwargs: object) -> bytearray:
        """Delegate using the legacy machine-first argument order."""
        return self.harvest_fn(machine, self.device, **kwargs)


@dataclass
class LegacyMessagingConnection(LegacyConnection):
    """Only modules with a send_msg hook expose messaging."""

    send_fn: SendMsgFn

    def send(self, content: DeviceMessage, **kwargs: object) -> DeviceMessage | None:
        """Pass the original device through to send_msg."""
        return self.send_fn(self.device, content, **kwargs)


@dataclass(frozen=True)
class LegacyDriver:
    """Bind an existing module's hooks without opening hardware."""

    connect_fn: ConnectFn
    harvest_fn: HarvestFn
    send_fn: SendMsgFn | None = None

    capability_id = DEVICE_CAPABILITY
    options_model = LegacyOptions

    def connect(self, options: LegacyOptions) -> LegacyConnection:
        """Open a legacy device and expose only the operations it supports."""
        device = self.connect_fn(**options.model_dump())
        if not isinstance(device, ConnectedDevice):
            raise TypeError("Legacy connect() must return a ConnectedDevice")
        if self.send_fn is not None:
            return LegacyMessagingConnection(device, self.harvest_fn, self.send_fn)
        return LegacyConnection(device, self.harvest_fn)


def legacy_plugin(module: ModuleType, alias: str) -> Plugin:
    """Adapt an already imported target without registering cmd2 command sets."""
    connect = getattr(module, "connect", None)
    harvest = getattr(module, "harvest", None)
    send = getattr(module, "send_msg", None)
    if not callable(connect) or not callable(harvest):
        raise TypeError("Expected get_plugin() or legacy connect() and harvest() hooks")
    if send is not None and not callable(send):
        raise TypeError("Legacy send_msg must be callable")
    return Plugin(
        metadata=PluginMetadata(id=alias, name=alias, version="0", api_version=1),
        capabilities=(LegacyDriver(connect, harvest, send),),
    )
