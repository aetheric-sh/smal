"""Device driver and connection interfaces shared by SMAL frontends."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final, Literal, Protocol, TypeAlias, TypeVar, runtime_checkable

from pydantic import BaseModel

from smal.plugins.contract import Capability

DEVICE_CAPABILITY: Final = "device"
DeviceMessage: TypeAlias = str | dict[str, Any] | bytes
Options = TypeVar("Options", bound=BaseModel)


@runtime_checkable
class ConnectedDevice(Protocol):
    """An open connection owned by the caller of connect."""

    def get_name(self) -> str:
        """Return a human-readable device name."""
        ...

    def get_connection_details(self) -> dict[str, Any] | None:
        """Return displayable connection details, excluding credentials."""
        ...

    def disconnect(self, **kwargs: object) -> bool:
        """Release the connection and report whether cleanup succeeded."""
        ...


@runtime_checkable
class MessagingDevice(ConnectedDevice, Protocol):
    """A connection that can exchange messages."""

    def send(self, content: DeviceMessage, **kwargs: object) -> DeviceMessage | None:
        """Send a message and return an optional response."""
        ...


@runtime_checkable
class DebugDevice(ConnectedDevice, Protocol):
    """A connection that can retrieve SMAL debug records."""

    def harvest(self, machine: str, **kwargs: object) -> bytes | bytearray:
        """Return serialized debug records for the named machine."""
        ...


@runtime_checkable
class DeviceDriver(Capability, Protocol[Options]):
    """A provider of connections configured by a driver-specific Pydantic model."""

    @property
    def capability_id(self) -> Literal["device"]:
        """Identify the provider as a device driver."""
        ...

    @property
    def options_model(self) -> type[Options]:
        """Declare the model used to validate each target independently."""
        ...

    def connect(self, options: Options) -> ConnectedDevice:
        """Open one connection or raise an exception after cleaning up on failure."""
        ...


def validate_driver(driver: Capability) -> DeviceDriver:
    """Check a declared device capability without connecting to hardware."""
    if not isinstance(driver, DeviceDriver) or driver.capability_id != DEVICE_CAPABILITY or not callable(driver.connect):
        raise TypeError("A device capability requires options_model and a callable connect(options)")
    model = driver.options_model
    if not isinstance(model, type) or not issubclass(model, BaseModel) or model is BaseModel:
        raise TypeError("Device options_model must be a Pydantic BaseModel subclass")
    return driver


def connect_device(driver: DeviceDriver[Options], options: dict[str, Any]) -> ConnectedDevice:
    """Validate target settings before opening a connection. The caller owns disconnect."""
    settings = driver.options_model.model_validate(options)
    device = driver.connect(settings)
    if not isinstance(device, ConnectedDevice):
        raise TypeError("Device driver connect() must return a ConnectedDevice")
    return device


@dataclass(frozen=True)
class DeviceTarget:
    """A named provider binding with independently validated connection options."""

    plugin: str
    driver: DeviceDriver
    options: dict[str, Any] = field(repr=False)

    def connect(self, **overrides: Any) -> ConnectedDevice:
        """Validate per-connection overrides without changing workspace settings."""
        return connect_device(self.driver, {**self.options, **overrides})
