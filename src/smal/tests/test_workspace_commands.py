"""Workspace command dispatch and local approvals."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from smal.core.context import create_runtime
from smal.core.trust import TrustStore
from smal.tests.test_commands import MACHINE, run_smal
from smal.tests.test_discovery import HEADER, PROVIDER

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

EXTENSION = """
from dataclasses import replace
from pathlib import Path
from smal.plugins.bundled.state_machines.validate import VALIDATE
Path("imported").touch()

def get_command():
    return replace(VALIDATE, name="inspectfile", aliases=("inspectalias",))
"""


def test_predefined(tmp_path: Path) -> None:
    """Use fixed tokens and workspace paths even when the caller has a shadow file."""
    root = tmp_path / "nested"
    root.mkdir()
    (tmp_path / "test file.smal").write_text("{}")
    (root / "test file.smal").write_text(MACHINE)
    (root / "extension.py").write_text(EXTENSION)
    (root / "demo.smalws").write_text(
        HEADER
        + """commands:
  check: {run: validate, args: ["test file.smal"]}
  loop: {run: check}
  inspectfile: {path: extension.py}
  invalid: {run: validate}
  grant: {run: trust, args: [add, evil.py]}
  reserved: {path: ../bad.py}
  help: {run: validate, args: [machine.smal]}
"""
    )
    options = ("--workspace", "nested", "--format", "json")
    result = run_smal(tmp_path, *options, "check")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["data"]["file"] == str(root / "test file.smal")
    for name in ("loop", "invalid", "grant", "reserved", "help", "inspectfile"):
        assert repr(name) in result.stderr
    assert run_smal(tmp_path, *options, "check", "extra").returncode != 0
    session = run_smal(tmp_path, *options, "repl", script="check\nworkspace reload\ncheck\nexit\n")
    assert session.stdout.count(result.stdout.strip()) == 2
    assert not (tmp_path / "imported").exists()


def test_extension_approval(tmp_path: Path) -> None:
    """Require a reviewed digest, skip stale approvals and revoke without loading code."""
    (tmp_path / "demo.smalws").write_text(HEADER + "commands: {inspectfile: {path: extension.py}}")
    (tmp_path / "test.smal").write_text(MACHINE)
    extension = tmp_path / "extension.py"
    marker = tmp_path / "imported"
    extension.write_text(EXTENSION)
    assert run_smal(tmp_path, "inspectalias", "test.smal").returncode != 0
    assert run_smal(tmp_path, "trust", "add", "extension.py").returncode == 0
    assert not marker.exists()
    info = run_smal(tmp_path, "--format", "json", "commands", "info", "inspectalias")
    assert json.loads(info.stdout)["data"]["commands"][0]["origin"] == "extension extension.py"
    assert marker.exists()
    marker.unlink()
    assert run_smal(tmp_path, "inspectalias", "test.smal").returncode == 0
    marker.unlink()
    extension.write_text(EXTENSION + "\n# changed")
    blocked = run_smal(tmp_path, "commands", "list")
    assert "changed since approval" in blocked.stderr
    assert "inspectalias" not in blocked.stdout
    assert not marker.exists()
    extension.write_text(EXTENSION)
    assert run_smal(tmp_path, "trust", "remove", "extension.py").returncode == 0
    assert not marker.exists()
    assert run_smal(tmp_path, "inspectfile", "test.smal").returncode != 0
    session = run_smal(
        tmp_path,
        "--trust-extension",
        "extension.py",
        "--format",
        "json",
        "repl",
        script="inspectalias test.smal\nworkspace deactivate\ncommands info inspectalias\nexit\n",
    )
    assert [json.loads(line)["ok"] for line in session.stdout.splitlines() if line.startswith("{")] == [True, True, False]
    assert "extension.py" not in run_smal(tmp_path, "trust", "list").stdout


def test_plugin_approval_reload(tmp_path: Path) -> None:
    """Reload applies saved decisions to providers and their dependent invocations."""
    (tmp_path / "demo.smalws").write_text(HEADER + "plugins: {demo: {path: plugin.py}}\ncommands: {check: {run: verify, args: [test.smal]}}")
    (tmp_path / "plugin.py").write_text(PROVIDER)
    (tmp_path / "test.smal").write_text(MACHINE)
    session = run_smal(
        tmp_path,
        "--format",
        "json",
        "repl",
        script="""trust add plugin.py
workspace reload
check
trust remove plugin.py
workspace reload
commands info check
exit
""",
    )
    results = [json.loads(line) for line in session.stdout.splitlines() if line.startswith("{")]
    assert [item["ok"] for item in results] == [True, True, True, True, True, False]
    assert results[2]["data"]["valid"]


def test_corrupt_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A broken store cannot authorize code or prevent independent commands."""
    path = tmp_path / "demo.smalws"
    path.write_text(HEADER + "commands: {inspectfile: {path: extension.py}}")
    (tmp_path / "extension.py").write_text(EXTENSION)
    store = tmp_path / "trust.json"
    store.write_text("{")
    monkeypatch.setattr("smal.core.trust.trust_path", lambda: store)
    runtime = create_runtime(workspace=path)
    assert runtime.commands.resolve("inspectfile") is None
    assert any("trust store" in warning for warning in runtime.warnings)
    assert runtime.approvals == TrustStore()
