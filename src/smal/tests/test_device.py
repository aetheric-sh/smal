"""Device contract tests without hardware or frontend dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from smal.core.context import create_runtime
from smal.plugins import DEVICE_CAPABILITY, ConnectedDevice, DebugDevice, DeviceDriver, MessagingDevice, Plugin, PluginMetadata, connect_device

if TYPE_CHECKING:
    from smal.plugins import DeviceMessage


class Options(BaseModel):
    """Simulated target configuration."""

    model_config = ConfigDict(extra="forbid")
    port: int = Field(gt=0)


@dataclass
class Connection:
    """A minimal connection with no optional operations."""

    port: int
    closed: bool = False

    def get_name(self) -> str:
        """Return the simulated device name."""
        return "loopback"

    def get_connection_details(self) -> dict[str, int]:
        """Return the configured port."""
        return {"port": self.port}

    def disconnect(self, **kwargs: object) -> bool:  # noqa: ARG002
        """Close the simulated connection."""
        self.closed = True
        return True


class Loopback(Connection):
    """Support messaging independently of debug operations."""

    def send(self, content: DeviceMessage, **kwargs: object) -> DeviceMessage:  # noqa: ARG002
        """Echo a message."""
        return content


class DebugProbe(Connection):
    """Provide debug data without messaging."""

    def harvest(self, machine: str, **kwargs: object) -> bytes:  # noqa: ARG002
        """Produce test data keyed by the machine name."""
        return machine.encode()


class Driver:
    """Record validated settings at the point of connection."""

    capability_id = DEVICE_CAPABILITY
    options_model = Options
    opened: Options | None = None

    def connect(self, options: Options) -> Loopback:
        """Simulate an open connection."""
        self.opened = options
        return Loopback(options.port)


def test_device_driver() -> None:
    """Resolve a driver by alias without opening it and validate before connecting."""
    runtime = create_runtime()
    driver = Driver()
    metadata = PluginMetadata(id="loopback", name="Loopback", version="1", api_version=1)
    runtime.plugins.register(Plugin(metadata, capabilities=(driver,)), alias="bench")
    assert runtime.plugins.device_driver("state_machines") is None
    assert runtime.plugins.device_driver("missing") is None
    selected = runtime.plugins.device_driver("bench")
    assert selected is driver
    assert isinstance(selected, DeviceDriver)
    with pytest.raises(ValidationError):
        connect_device(selected, {"port": 0})
    assert driver.opened is None
    connection = connect_device(selected, {"port": 7})
    assert driver.opened == Options(port=7)
    assert connection.get_connection_details() == {"port": 7}
    assert isinstance(connection, MessagingDevice)
    assert not isinstance(connection, DebugDevice)
    for content in ("hello", b"hello", {"hello": True}):
        assert connection.send(content) == content
    assert connection.disconnect()
    assert isinstance(connection, Loopback)
    assert connection.closed


def test_optional_operations() -> None:
    """A connection may implement neither optional operation or just harvesting."""
    plain = Connection(1)
    assert isinstance(plain, ConnectedDevice)
    assert not isinstance(plain, (MessagingDevice, DebugDevice))
    probe = DebugProbe(1)
    assert isinstance(probe, DebugDevice)
    assert not isinstance(probe, MessagingDevice)
    assert probe.harvest("machine") == b"machine"


def test_invalid_driver() -> None:
    """Reject an invalid options model before publishing the plugin."""

    class InvalidDriver(Driver):
        options_model = dict

    runtime = create_runtime()
    metadata = PluginMetadata(id="invalid", name="Invalid", version="1", api_version=1)
    with pytest.raises(TypeError, match="options_model"):
        runtime.plugins.register(Plugin(metadata, capabilities=(InvalidDriver(),)))
    assert runtime.plugins.resolve("invalid") is None


def test_invalid_connection() -> None:
    """Reject a driver that fails to return a live connection."""

    class BrokenDriver:
        capability_id = DEVICE_CAPABILITY
        options_model = Options

        def connect(self, options: Options) -> None:
            """Simulate an old driver returning None on failure."""

    with pytest.raises(TypeError, match="ConnectedDevice"):
        connect_device(BrokenDriver(), {"port": 1})
