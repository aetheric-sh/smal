"""End-to-end device operations and session lifetime tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from smal.core.context import create_runtime
from smal.tests.test_commands import run_smal
from smal.tests.test_targets import LEGACY, MANIFEST


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Use a simulated workspace with an observable device lifecycle."""
    (tmp_path / "test.smalws").write_text(MANIFEST)
    (tmp_path / "board.py").write_text(
        LEGACY.replace(
            "def send_msg(device, content, **kwargs):",
            """def send_msg(device, content, **kwargs):
    print("driver output")
    if content == "bytes":
        return bytes([255])
    if content == "fail":
        raise RuntimeError("transfer failed")""",
        )
    )
    return tmp_path


@pytest.mark.parametrize(("content", "status"), [("ok", 0), ("fail", 1)])
def test_temporary_connection(workspace: Path, content: str, status: int) -> None:
    """The CLI closes on success or failure while keeping JSON parseable."""
    result = run_smal(workspace, "--trust-plugin", "board.py", "--format", "json", "msg", "send", "--target", "bench", content)
    assert result.returncode == status, result.stderr
    assert "driver output" in result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] == (status == 0)
    if status:
        assert payload["diagnostics"][0]["message"] == "transfer failed"
    else:
        assert payload["data"]["value"] == "echo-1-ok"
    assert (workspace / "closed").read_text() == "1"


def test_target_lookup(workspace: Path) -> None:
    """Listing and inspecting targets never opens hardware."""
    options = ("--trust-plugin", "board.py", "--format", "json")
    result = run_smal(workspace, *options, "targets", "list")
    assert json.loads(result.stdout)["data"]["value"] == {"bench": "board", "spare": "board"}
    result = run_smal(workspace, *options, "targets", "info", "bench")
    assert json.loads(result.stdout)["data"]["value"] == {"plugin": "board"}
    assert run_smal(workspace, *options, "connect", "bench").returncode == 1
    assert not (workspace / "opened").exists()
    result = run_smal(workspace, *options, "cinfo", "--target", "spare")
    assert json.loads(result.stdout)["data"]["value"]["details"] == {"port": 2}
    assert (workspace / "closed").read_text() == "2"


def test_borrow_connection(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nested operations preserve the session and refuse implicit target changes."""
    monkeypatch.chdir(workspace)
    runtime = create_runtime(workspace=workspace / "test.smalws", trusted_files=frozenset({workspace / "board.py"}))
    current = runtime.connect("bench")
    with runtime.connection(None) as borrowed:
        assert borrowed is current
    with pytest.raises(RuntimeError, match="switching targets"), runtime.connection("spare"):
        pytest.fail("Opened a different target")
    assert runtime.active_connection is current
    assert not (workspace / "closed").exists()
    runtime.disconnect()
    assert runtime.active_target is None
    assert runtime.active_connection is None


def test_debug_session(tmp_path: Path) -> None:
    """Both frontends resolve the same machine and the REPL retains device state."""
    root = Path(__file__).resolve().parents[3] / "examples"
    options = ("--workspace", str(root), "--trust-plugin", str(root / "turnstile_driver.py"), "--format", "json")
    result = run_smal(tmp_path, *options, "debug", "run", "--machine", "Turnstile", "--target", "bench")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["data"]["value"] == {"machine": "Turnstile", "entries": []}
    session = run_smal(tmp_path, *options, "repl", script="connect bench\nmsg send coin\nmsg send status\ndebug run\ndisconnect\nexit\n")
    replies = [json.loads(line) for line in session.stdout.splitlines() if line.startswith("{")]
    assert len(replies) == 5, session.stderr
    assert all(reply["ok"] for reply in replies)
    assert replies[2]["data"]["value"] == "Unlocked"
    assert "CoinInserted" in replies[3]["data"]["value"]["entries"][0]["description"]


def test_binary_reply(workspace: Path) -> None:
    """Binary device replies have a JSON-safe representation."""
    result = run_smal(workspace, "--trust-plugin", "board.py", "--format", "json", "msg", "send", "--target", "bench", "bytes")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["data"]["value"] == "_w=="


def test_disconnect_failure(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed disconnect leaves the session intact for retry."""
    monkeypatch.chdir(workspace)
    runtime = create_runtime(workspace=workspace / "test.smalws", trusted_files=frozenset({workspace / "board.py"}))
    device = runtime.connect("bench")
    with monkeypatch.context() as patch:
        patch.setattr(device, "disconnect", lambda: False)
        with pytest.raises(RuntimeError, match="disconnect failed"):
            runtime.disconnect()
        assert runtime.active_connection is device
        assert runtime.active_target == "bench"
    runtime.disconnect()


def test_unsupported_message(workspace: Path) -> None:
    """A harvest-only provider rejects a send operation and still closes."""
    (workspace / "board.py").write_text(LEGACY.split("def send_msg", 1)[0])
    result = run_smal(workspace, "--trust-plugin", "board.py", "--format", "json", "msg", "send", "--target", "bench", "test")
    assert result.returncode == 1
    assert "does not support messaging" in json.loads(result.stdout)["diagnostics"][0]["message"]
    assert (workspace / "closed").read_text() == "1"
