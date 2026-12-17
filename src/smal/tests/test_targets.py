"""Exercise legacy and native workspace targets without physical hardware."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from smal.core.context import create_runtime
from smal.core.workspace import Workspace
from smal.plugins import DebugDevice, MessagingDevice
from smal.tests.test_commands import run_smal

MANIFEST = """schema: 1
name: Test
supported_smal_version: ">=0"
plugins:
  board: {path: board.py}
targets:
  bench: {plugin: board, options: {port: 1}}
  spare: {plugin: board, options: {port: 2}}
"""

LEGACY = """
from pathlib import Path

class Device:
    def __init__(self, port):
        self.port = port
        Path("opened").write_text(str(port))

    def get_name(self):
        return f"port-{self.port}"

    def get_connection_details(self):
        return {"port": self.port}

    def disconnect(self, **kwargs):
        Path("closed").write_text(str(self.port))
        return True

def connect(port):
    return Device(port)

def harvest(name, device, **kwargs):
    return bytearray(f"{device.port}:{name}".encode())

def send_msg(device, content, **kwargs):
    return f"echo-{device.port}-{content}"
"""

NATIVE = """
from pydantic import BaseModel, Field
from smal.plugins import Plugin, PluginMetadata

class Options(BaseModel):
    port: int = Field(gt=0)

class Device:
    def get_name(self):
        return f"port-{self.port}"

    def get_connection_details(self):
        return {"port": self.port}

    def disconnect(self, **kwargs):
        return True

    def send(self, content, **kwargs):
        return f"echo-{self.port}-{content}"

class Driver:
    capability_id = "device"
    options_model = Options

    def connect(self, options):
        device = Device()
        device.port = options.port
        return device

def get_plugin():
    metadata = PluginMetadata(id="native", name="Native", version="1", api_version=1)
    return Plugin(metadata, capabilities=(Driver(),))
"""


@pytest.mark.parametrize("source", [LEGACY, NATIVE], ids=["legacy", "native"])
def test_repl_targets(tmp_path: Path, source: str) -> None:
    """Expose the same operations for both driver styles."""
    (tmp_path / "board.py").write_text(source)
    (tmp_path / "test.smalws").write_text(MANIFEST)
    result = run_smal(
        tmp_path,
        "--trust-plugin",
        "board.py",
        "repl",
        script="targets list\nconnect unknown\nconnect bench -p port=3\nconnect spare\nmsg send hello\ndisconnect\nconnect spare\nmsg send again\nexit\n",
    )
    assert result.returncode == 0, result.stderr
    assert "bench (board)" in result.stdout
    assert "echo-3-hello" in result.stdout
    assert "echo-2-again" in result.stdout
    if source == LEGACY:
        assert (tmp_path / "closed").read_text() == "2"


def test_legacy_hooks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A harvest-only module advertises no messaging and opens only on demand."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "board.py"
    path.write_text(LEGACY.split("def send_msg", maxsplit=1)[0])
    manifest = tmp_path / "test.smalws"
    manifest.write_text(MANIFEST)
    assert not create_runtime(workspace=manifest).targets
    runtime = create_runtime(workspace=manifest, trusted_files=frozenset({path}))
    assert not (tmp_path / "opened").exists()
    device = runtime.targets["bench"].connect()
    assert isinstance(device, DebugDevice)
    assert not isinstance(device, MessagingDevice)
    assert device.harvest("Turnstile") == b"1:Turnstile"
    assert device.get_connection_details() == {"port": 1}
    assert device.disconnect()


def test_target_validation(tmp_path: Path) -> None:
    """Isolate malformed declarations, missing drivers and rejected settings."""
    path = tmp_path / "board.py"
    path.write_text(NATIVE)
    manifest = tmp_path / "test.smalws"
    manifest.write_text(
        MANIFEST
        + """  malformed: {}
  missing: {plugin: absent}
  undeclared: {plugin: native, options: {port: 1}}
  invalid: {plugin: board, options: {port: -1}}
"""
    )
    workspace = Workspace.from_yaml(MANIFEST)
    assert Workspace.from_yaml(workspace.to_yaml()) == workspace
    runtime = create_runtime(workspace=manifest, trusted_files=frozenset({path}))
    assert set(runtime.targets) == {"bench", "spare"}
    for name in ("malformed", "missing", "undeclared", "invalid"):
        assert any(repr(name) in warning for warning in runtime.warnings)
    with pytest.raises(ValidationError):
        runtime.targets["bench"].connect(port=0)
    assert runtime.targets["bench"].options == {"port": 1}


def test_direct_module(tmp_path: Path) -> None:
    """Explicit module connections still work outside a workspace."""
    (tmp_path / "board.py").write_text(LEGACY)
    result = run_smal(tmp_path, "--no-workspace", "repl", script="connect -m board.py -p port=4\nmsg send hello\nexit\n")
    assert result.returncode == 0, result.stderr
    assert "echo-4-hello" in result.stdout
    assert (tmp_path / "closed").read_text() == "4"


def test_turnstile_example() -> None:
    """Decode the example driver's records against its companion machine."""
    from smal.schemas.debug import SMALDebugEntry
    from smal.schemas.machine import Machine

    root = Path(__file__).resolve().parents[3] / "examples"
    runtime = create_runtime(workspace=root / "turnstile.smalws", trusted_files=frozenset({root / "turnstile_driver.py"}))
    machine = Machine.from_file(root / "machine.smal")
    device = runtime.targets["bench"].connect()
    assert isinstance(device, MessagingDevice)
    assert isinstance(device, DebugDevice)
    assert device.send("status") == "Locked"
    assert device.send("coin") == "Unlocked"
    assert device.send("pass") == "Locked"
    records = SMALDebugEntry.deserialize_entries_from_bytes(bytearray(device.harvest(machine.name)))
    first, second = [entry.payload.display(machine) for entry in records]
    assert "Locked(2) --[CoinInserted(1)]--> Unlocked(3)" in first
    assert "Unlocked(3) --[PersonPassed(2)]--> Locked(2)" in second
    assert device.harvest(machine.name) == b""
    assert device.disconnect()
