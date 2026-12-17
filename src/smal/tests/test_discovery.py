"""Workspace provider discovery, trust and startup isolation."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

import pytest

from smal.core.context import create_runtime
from smal.core.workspace import Workspace, find_workspace
from smal.plugins.discovery import discover_plugins
from smal.tests.test_commands import MACHINE, run_session, run_smal

if TYPE_CHECKING:
    from pathlib import Path

HEADER = 'schema: 1\nname: Test\nsupported_smal_version: ">=0"\n'
PROVIDER = """
from dataclasses import replace
from smal.plugins import Plugin, PluginMetadata
from smal.plugins.bundled.state_machines.validate import VALIDATE
print("provider imported")

def get_plugin():
    return Plugin(
        metadata=PluginMetadata(id="custom", name="Custom", version="1", api_version=1),
        commands=(replace(VALIDATE, provider="custom", name="verify"),),
    )
"""


def test_workspace_selection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the nearest directory and require explicit disambiguation."""
    nested = tmp_path / "nested"
    nested.mkdir()
    monkeypatch.chdir(nested)
    outer = tmp_path / "outer.smalws"
    outer.write_text(HEADER)
    assert find_workspace() == outer
    inner = nested / "inner.smalws"
    inner.write_text(HEADER)
    assert find_workspace() == inner
    assert find_workspace(tmp_path) == outer
    (nested / "other.smalws").write_text(HEADER)
    with pytest.raises(ValueError, match="Multiple workspaces"):
        find_workspace()
    assert find_workspace(inner) == inner


def test_isolated_discovery(tmp_path: Path) -> None:
    """Never execute untrusted files, duplicate declarations or escaping links."""
    root = tmp_path / "workspace"
    root.mkdir()
    manifest = root / "demo.smalws"
    manifest.write_text(
        HEADER
        + """plugins:
  invalid: {path: ../outside.py}
  link: {path: link.py}
  missing: {path: missing.py}
  untrusted: {path: untrusted.py}
  incompatible: {path: incompatible.py}
  conflict: {path: conflict.py}
  reserved: {path: reserved.py}
  broken: {path: broken.py}
  board: {path: good.py}
  duplicate: {path: good.py}
"""
    )
    marker = tmp_path / "imported"
    sentinel = f"from pathlib import Path\nPath({str(marker)!r}).touch()"
    outside = tmp_path / "outside.py"
    outside.write_text(sentinel)
    (root / "link.py").symlink_to(outside)
    (root / "untrusted.py").write_text(sentinel)
    (root / "incompatible.py").write_text(PROVIDER.replace("api_version=1", "api_version=2"))
    (root / "conflict.py").write_text(PROVIDER.replace('"verify"', '"validate"'))
    (root / "reserved.py").write_text(PROVIDER.replace('"verify"', '"help"'))
    (root / "broken.py").write_text('raise SystemExit("oops")')
    (root / "good.py").write_text(PROVIDER)
    files = frozenset(path for path in root.glob("*.py") if path.name != "untrusted.py")
    runtime = create_runtime(workspace=manifest, trusted_files=files)
    assert not marker.exists()
    assert runtime.plugins.resolve("board") is runtime.plugins.resolve("custom")
    assert runtime.commands.resolve("verify") is not None
    assert runtime.commands.resolve("validate") is not None
    for name in ("invalid", "link", "missing", "untrusted", "incompatible", "conflict", "reserved", "broken", "duplicate"):
        assert any(repr(name) in warning for warning in runtime.warnings)


def test_compatibility_before_import(tmp_path: Path) -> None:
    """A trusted provider cannot execute during incompatible startup."""
    module = tmp_path / "provider.py"
    module.write_text('raise RuntimeError("imported")')
    manifest = tmp_path / "demo.smalws"
    manifest.write_text(HEADER.replace(">=0", ">=999") + "plugins: {demo: {path: provider.py}}")
    with pytest.raises(ValueError, match=r"Running SMAL .*Required range is >=999"):
        create_runtime(workspace=manifest, trusted_files=frozenset({module}))
    for command in ("repl", "validate"):
        result = run_smal(tmp_path, "--workspace", str(manifest), command)
        assert result.returncode != 0
        assert "Running SMAL" in result.stderr
        assert ">=999" in result.stderr
    assert run_smal(tmp_path, "--no-workspace", "--help").returncode == 0


def test_installed_discovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve only the requested entry point and defer imports until trusted."""
    manifest = tmp_path / "demo.smalws"
    manifest.write_text(HEADER + "plugins: {external: {entry_point: acme.demo}}")
    package = tmp_path / "sample_provider-1.0.dist-info"
    package.mkdir()
    (package / "METADATA").write_text("Name: sample-provider\nVersion: 1.0\n")
    (package / "entry_points.txt").write_text("[smal.plugins]\nacme.demo = sample_provider:get_plugin\n")
    (tmp_path / "sample_provider.py").write_text(PROVIDER)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr("smal.core.trust.trust_path", lambda: tmp_path / "trust.json")
    candidate = next(discover_plugins(Workspace.from_file(manifest), tmp_path, []))
    assert candidate.source.name == "acme.demo"
    assert create_runtime(workspace=manifest).warnings
    assert "sample_provider" not in sys.modules
    try:
        standalone = create_runtime()
        trust = standalone.commands.resolve("trust")
        assert trust is not None
        args = trust.parser().parse_args(["add", "--entry-point", "acme.demo"])
        assert trust.execute(standalone, args).ok
        assert "sample_provider" not in sys.modules
        assert create_runtime(workspace=manifest).loaded_plugins == {"external"}
        (package / "METADATA").write_text("Name: sample-provider\nVersion: 2.0\n")
        assert not create_runtime(workspace=manifest).loaded_plugins
        assert trust.execute(standalone, trust.parser().parse_args(["remove", "--entry-point", "acme.demo"])).ok
        runtime = create_runtime(workspace=manifest, trusted_entry_points=frozenset({"acme.demo"}))
        assert not runtime.warnings
        assert runtime.plugins.resolve("external") is not None
        assert runtime.commands.resolve("verify") is not None
    finally:
        sys.modules.pop("sample_provider", None)


def test_frontends(tmp_path: Path) -> None:
    """Expose the same trusted plugin to both frontends with clean one-shot JSON."""
    (tmp_path / "demo.smalws").write_text(HEADER + "settings: {format: json}\nplugins: {bad: {path: absent.py}, good: {path: good.py}}")
    (tmp_path / "good.py").write_text(PROVIDER)
    (tmp_path / "test.smal").write_text(MACHINE)
    options = ("--trust-plugin", "good.py")
    result = run_smal(tmp_path, *options, "verify", "test.smal")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["ok"]
    assert "provider imported" in result.stderr
    assert "absent.py" in result.stderr
    session = run_smal(tmp_path, *options, "repl", script="verify test.smal\nexit\n")
    assert result.stdout in session.stdout
    assert run_smal(tmp_path, "verify", "test.smal").returncode != 0
    assert run_smal(tmp_path, "validate", "test.smal").returncode == 0
    assert "verify" in run_smal(tmp_path, *options, "--help").stdout


def test_workspace_lifecycle(tmp_path: Path) -> None:
    """Swap registries and resources together and retain the last usable workspace on failure."""
    (tmp_path / "good.py").write_text(PROVIDER)
    (tmp_path / "test.smal").write_text(MACHINE)
    (tmp_path / "demo.smalws").write_text(
        HEADER + "settings: {format: json, machine: test.smal}\nresources: {machines: ['*.smal']}\nplugins: {board: {path: good.py}}"
    )
    (tmp_path / "bad.smalws").write_text(HEADER.replace(">=0", ">=999"))
    result = run_session(
        tmp_path,
        """
from pathlib import Path
from smal.core.context import create_runtime
from smal.repl.repl_main import SMALREPL

initial = create_runtime(trusted_files=frozenset({Path("good.py")}))
app = SMALREPL(runtime=initial)
app.aliases["verify"] = "help"
app.onecmd("workspace activate demo.smalws")
assert app.runtime is initial
assert app.aliases.pop("verify") == "help"
app.onecmd("workspace activate demo.smalws")
active = app.runtime
assert active.active_machine.name == "Test"
assert active.output_format == "json"
assert active.interactive and hasattr(app, "do_verify")
app.onecmd("verify test.smal")
app.onecmd("workspace activate bad.smalws")
assert app.runtime is active
path = Path("demo.smalws")
original = path.read_text()
path.write_text("name: [")
app.onecmd("workspace reload")
assert app.runtime is active and hasattr(app, "do_verify")
path.write_text(original.replace("name: Test", "name: Revised"))
Path("added.smal").touch()
active.active_connection = object()
app.onecmd("workspace deactivate")
assert app.runtime is active
active.active_connection = None
app.onecmd("workspace reload")
assert app.runtime.manifest.name == "Revised"
assert "added.smal" in app.runtime.resources.machines
assert hasattr(app, "do_verify")
app.onecmd("workspace deactivate")
assert app.runtime.workspace is None and app.runtime.active_machine is None
assert app.runtime.output_format == "text"
assert not app.runtime.resources.machines
assert not hasattr(app, "do_verify")
assert app.runtime.commands.resolve("verify") is None
app.onecmd("workspace info")
app.postloop()
""",
    )
    assert result.returncode == 0, result.stderr
    assert "Disconnect from the device" in result.stdout
    assert "No active workspace" in result.stdout


def test_workspace_switch_format_override(tmp_path: Path) -> None:
    """Keep the explicit CLI format through every REPL transition."""
    (tmp_path / "demo.smalws").write_text(HEADER)
    session = run_smal(
        tmp_path,
        "--no-workspace",
        "--format",
        "json",
        "repl",
        script="workspace reload\nworkspace activate .\nworkspace reload\nworkspace deactivate\nworkspace deactivate\nexit\n",
    )
    assert [json.loads(line)["ok"] for line in session.stdout.splitlines() if line.startswith("{")] == [False, True, True, True, False]
    assert run_smal(tmp_path, "workspace", "reload").returncode == 1
