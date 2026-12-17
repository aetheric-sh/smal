"""Shared command and installed console integration tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import sysconfig
from dataclasses import replace
from pathlib import Path

import cmd2
import pytest

from smal.core.context import Runtime, create_runtime
from smal.plugins.bundled.state_machines.validate import VALIDATE, ValidateArgs, validate
from smal.repl.cmd_sets.registered import registered_commands

MACHINE = "machine: Test\nversion: 1.0.0\nstates: [{name: Start, type: initial}]\n"


def run_smal(root: Path, *args: str, script: str = "") -> subprocess.CompletedProcess[str]:
    """Run the installed script with isolated app data and history."""
    executable = Path(sysconfig.get_path("scripts")) / ("smal.exe" if os.name == "nt" else "smal")
    return subprocess.run(
        [executable, *args],
        cwd=root,
        input=script,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        env={**os.environ, "HOME": str(root), "XDG_DATA_HOME": str(root), "APPDATA": str(root), "LOCALAPPDATA": str(root)},
    )


def test_registry() -> None:
    """A collision cannot publish a partial command or affect another runtime."""
    registry = Runtime().commands
    registry.register(VALIDATE)
    command = replace(VALIDATE, name="inspect", aliases=("i",))
    registry.register(command)
    assert registry.resolve("i") is command
    assert registry.commands() == [VALIDATE, command]
    with pytest.raises(ValueError, match=r"external.*state_machines"):
        registry.register(replace(command, provider="external", name="another", aliases=("a", "i")))
    assert registry.resolve("another") is registry.resolve("a") is None
    assert create_runtime().commands.resolve("i") is None


def test_repl_name_conflicts() -> None:
    """Registered commands displace user aliases, while cmd2 protects existing commands."""
    app = cmd2.Cmd(allow_cli_args=False)
    app.aliases["validate"] = "help"
    app.register_command_set(registered_commands(create_runtime()))
    assert "validate" not in app.aliases
    for name in ("help", "validate"):
        runtime = Runtime()
        runtime.commands.register(replace(VALIDATE, name=name))
        with pytest.raises(cmd2.CommandSetRegistrationError):
            app.register_command_set(registered_commands(runtime))


@pytest.mark.parametrize(
    ("name", "contents", "valid"),
    [
        ("test.smal", MACHINE, True),
        ("bad.smal", "{", False),
        ("missing.smal", None, False),
        ("file.txt", MACHINE, False),
        ("test.j2", "{{ machine.name }}", True),
        ("bad.j2", "{{ unknown }}", False),
    ],
)
def test_validation(tmp_path: Path, name: str, contents: str | None, valid: bool) -> None:
    """Both renderers use the same response."""
    path = tmp_path / name
    if contents is not None:
        path.write_text(contents)
    result = validate(create_runtime(), ValidateArgs(file=path))
    assert result.ok is valid
    assert bool(result.diagnostics) is not valid
    assert str(path) in result.render("text")
    assert json.loads(result.render("json"))["data"] == {"file": str(path), "valid": valid}


@pytest.mark.parametrize(
    ("args", "status"),
    [
        (("--help",), 0),
        (("validate", "--help"), 0),
        (("validate",), 2),
        (("unknown",), 2),
        (("validate", "missing.smal"), 1),
    ],
)
def test_console(tmp_path: Path, args: tuple[str, ...], status: int) -> None:
    """Check help and errors without entering the command loop."""
    result = run_smal(tmp_path, *args)
    assert result.returncode == status
    if status == 2:
        assert result.stderr
        assert not result.stdout
    else:
        assert result.stdout
        assert not result.stderr
    if args == ("validate", "--help"):
        assert "--enforce-rules" in result.stdout


def test_option_like_path(tmp_path: Path) -> None:
    """Preserve the command parser's end-of-options marker."""
    (tmp_path / "-file.smal").write_text(MACHINE)
    result = run_smal(tmp_path, "validate", "--", "-file.smal")
    assert result.returncode == 0
    assert result.stdout.strip() == "-file.smal: valid"


def test_literal_path(tmp_path: Path) -> None:
    """Shell arguments never pass through cmd2 line parsing."""
    name = "a 'quoted' & b.smal" if os.name == "nt" else "a 'quoted' | b > c; d.smal"
    (tmp_path / name).write_text(MACHINE)
    result = run_smal(tmp_path, "--format", "json", "validate", name)
    assert result.returncode == 0
    assert not result.stderr
    assert json.loads(result.stdout)["data"]["file"] == name


@pytest.mark.parametrize("launch", [(), ("repl",)])
def test_session(tmp_path: Path, launch: tuple[str, ...]) -> None:
    """A failed command leaves the session usable and matches one-shot diagnostics."""
    (tmp_path / "bad.j2").write_text("{{ unknown }} {{ other }}")
    (tmp_path / "valid file.smal").write_text(MACHINE)
    cli = run_smal(tmp_path, "--format", "json", "validate", "bad.j2")
    assert cli.returncode == 1
    session = run_smal(tmp_path, "--format", "json", *launch, script='help validate\nvalidate bad.j2\nvalidate "valid file.smal"\ncinfo\nexit\n')
    assert session.returncode == 0
    assert "--enforce-rules" in session.stdout
    failed, success, disconnected = [json.loads(line) for line in session.stdout.splitlines() if line.startswith("{")]
    assert not disconnected["ok"]
    assert "No active device" in disconnected["diagnostics"][0]["message"]
    assert failed == json.loads(cli.stdout)
    assert len(failed["diagnostics"]) == 2
    assert failed["diagnostics"][0]["code"] == "UNDEFINED_VARIABLE"
    assert failed["diagnostics"][0]["location"] == [1, 3]
    assert success["ok"]


def run_session(tmp_path: Path, script: str) -> subprocess.CompletedProcess[str]:
    """Run a scripted REPL with isolated persistence and history."""
    return subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
        env={**os.environ, "HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path), "APPDATA": str(tmp_path), "LOCALAPPDATA": str(tmp_path)},
    )


def test_session_settings_and_alias(tmp_path: Path) -> None:
    """Exercise cached and persisted settings, registered aliases and completion in an isolated interpreter."""
    (tmp_path / "broken.smal").write_text("{}")
    (tmp_path / "unreachable.smal").write_text(MACHINE.replace("}]", "}, {name: Unused}]"))
    script = """
from dataclasses import replace
from smal.core.context import create_runtime
from smal.plugins.bundled.state_machines.validate import VALIDATE
from smal.repl.helpers import get_persistence
from smal.repl.repl_main import SMALREPL

runtime = create_runtime("json")
runtime.commands.register(replace(VALIDATE, name="inspectfile", aliases=("checkfile",)))
app = SMALREPL(runtime=runtime)
settings = get_persistence()
before = settings.rules.copy()
saved = settings.DEFAULT_PATH.read_bytes()
assert app.complete("bro", "validate bro", 9, 12)
app.onecmd("help checkfile")
app.onecmd("validate broken.smal")
assert settings.rules == before
assert settings.DEFAULT_PATH.read_bytes() == saved
app.onecmd("checkfile unreachable.smal")
app.onecmd("validate -e unreachable.smal")
app.postloop()
"""
    result = run_session(tmp_path, script)
    assert result.returncode == 0, result.stderr
    assert "Usage: checkfile" in result.stdout
    assert [json.loads(line)["ok"] for line in result.stdout.splitlines() if line.startswith("{")] == [False, True, False]


def test_workspace_management(tmp_path: Path) -> None:
    """Initialize once, inspect discovered resources, and enforce warning policy."""
    root = tmp_path / "firmware"
    created = run_smal(tmp_path, "workspace", "init", "Board", "--path", "firmware")
    assert created.returncode == 0, created.stderr
    path = root / "Board.smalws"
    original = path.read_text()
    assert run_smal(root, "workspace", "init", "Other").returncode == 1
    assert path.read_text() == original
    assert not (root / "Other.smalws").exists()
    assert run_smal(tmp_path, "workspace", "init", "../escape").returncode == 1
    (root / "machine.smal").write_text(MACHINE)
    info = json.loads(run_smal(root, "--format", "json", "workspace", "info").stdout)["data"]
    assert info["name"] == "Board"
    assert info["compatible"]
    assert info["resources"] == {"machines": 1, "templates": 0, "scripts": 0}
    result = run_smal(tmp_path, "--format", "json", "--workspace", "firmware", "workspace", "validate")
    assert result.returncode == 0
    assert [d["severity"] for d in json.loads(result.stdout)["diagnostics"]] == ["warning", "warning"]
    assert run_smal(root, "workspace", "validate", "--strict").returncode == 1
    (root / "test.smalscr").touch()
    (root / "test.j2").touch()
    assert run_smal(root, "workspace", "validate", "--strict").returncode == 0


def test_workspace_validation_isolated(tmp_path: Path) -> None:
    """A broken ambient workspace cannot prevent validation of another manifest."""
    broken = tmp_path / "bad.smalws"
    broken.write_text("name: [")
    result = run_smal(tmp_path, "--format", "json", "workspace", "validate")
    assert result.returncode == 1
    assert str(broken) in json.loads(result.stdout)["diagnostics"][0]["message"]
    created = run_smal(tmp_path, "workspace", "init", "--interactive", "--path", "other", script="Good\n")
    assert created.returncode == 0, created.stderr
    assert run_smal(tmp_path, "workspace", "validate", "other/Good.smalws").returncode == 0
    broken.write_text("schema: 1\nname: Bad\nsupported_smal_version: '>=9999'\n")
    result = run_smal(tmp_path, "workspace", "validate")
    assert result.returncode == 1
    assert ">=9999" in result.stdout
    result = run_smal(tmp_path, "--workspace", "other", "repl", script="workspace validate bad.smalws\nworkspace info\nquit\n")
    assert ">=9999" in result.stdout
    assert "Name: Good" in result.stdout


def test_workspace_command_references(tmp_path: Path) -> None:
    """Check collisions, missing commands and missing files without dispatch."""
    (tmp_path / "bad.smalws").write_text(
        "schema: 1\nname: Bad\nsupported_smal_version: '>=0'\ncommands:\n  workspace: {run: unknown}\n  tool: {path: missing.py}\n"
    )
    result = run_smal(tmp_path, "workspace", "validate")
    assert result.returncode == 1
    assert all(message in result.stdout for message in ("already registered", "unknown command", "missing.py"))
