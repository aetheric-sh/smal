"""A simulated turnstile controller. No hardware or third-party device SDK required."""

import struct
from time import monotonic

from pydantic import BaseModel, ConfigDict, Field

from smal.plugins import DEVICE_CAPABILITY, DeviceMessage, Plugin, PluginMetadata
from smal.schemas.debug import SMALDebugEntryType


class Options(BaseModel):
    """Settings for one turnstile, validated before connecting."""

    model_config = ConfigDict(extra="forbid")
    gate: str = Field(min_length=1)


class Turnstile:
    """One connection, with independent state and a buffer of unread debug records."""

    def __init__(self, options: Options) -> None:
        """Open the simulated device. A physical driver would open its transport here."""
        self.gate = options.gate
        self.state = "Locked"
        self.started = monotonic()
        self.records = bytearray()
        self.closed = False

    def get_name(self) -> str:
        """Identify this connection in the REPL prompt."""
        return self.gate

    def get_connection_details(self) -> dict[str, str]:
        """Expose non-sensitive details for cinfo."""
        return {"transport": "simulated", "state": self.state}

    def send(self, content: DeviceMessage, **kwargs: object) -> str:  # noqa: ARG002
        """Handle status, coin, and pass messages."""
        if self.closed:
            raise ConnectionError("Turnstile disconnected")
        if not isinstance(content, str):
            raise TypeError("Expected a text command")
        command = content.strip().lower()
        if command == "status":
            return self.state

        # State, event and transition IDs match examples/machine.smal.
        if command == "coin" and self.state == "Locked":
            self._record(source=2, target=3, event=1, transition=2)
            self.state = "Unlocked"
        elif command == "pass" and self.state == "Unlocked":
            self._record(source=3, target=2, event=2, transition=3)
            self.state = "Locked"
        else:
            raise ValueError(f"Cannot process {command!r} while {self.state}")
        return self.state

    def _record(self, *, source: int, target: int, event: int, transition: int) -> None:
        # Little-endian SMAL header followed by a transition payload with status 0.
        elapsed_ms = int((monotonic() - self.started) * 1000) % (2**32)
        kind = SMALDebugEntryType.ENTRY_TYPE_STATE_TRANSITION
        self.records.extend(struct.pack("<IIHHHhI", kind, elapsed_ms, source, target, event, 0, transition))

    def harvest(self, machine: str, **kwargs: object) -> bytes:  # noqa: ARG002
        """Drain unread records. A physical driver would read these from firmware."""
        if self.closed:
            raise ConnectionError("Turnstile disconnected")
        if machine != "Turnstile":
            raise ValueError(f"Unknown machine {machine!r}")
        data = bytes(self.records)
        self.records.clear()
        return data

    def disconnect(self, **kwargs: object) -> bool:  # noqa: ARG002
        """Release resources when the session ends."""
        self.closed = True
        return True


class TurnstileDriver:
    """Create a separate connection for each configured target."""

    capability_id = DEVICE_CAPABILITY
    options_model = Options

    def connect(self, options: Options) -> Turnstile:
        """Open the requested gate only when the user connects."""
        return Turnstile(options)


def get_plugin() -> Plugin:
    """Describe this plugin without connecting to a device."""
    return Plugin(
        metadata=PluginMetadata(id="turnstile.simulator", name="Turnstile simulator", version="1.0.0", api_version=1),
        capabilities=(TurnstileDriver(),),
    )
