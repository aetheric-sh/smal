"""Workspace policy precedence across machine analysis and both frontends."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from smal.core.context import create_runtime
from smal.diagramming.mermaid import render_mermaid_diagram
from smal.plugins.bundled.state_machines.validate import ValidateArgs, validate
from smal.tests.test_commands import run_smal
from smal.tests.test_discovery import HEADER
from smal.utilities.persistence import SMALPersistence

if TYPE_CHECKING:
    from pathlib import Path

RULE = "no-transition-out-of-final-or-terminal"
HIDE_EXIT = "hide-composite-to-root-simple-state-transitions"
HIDE_INITIAL = "hide-composite-to-initial-substate-transitions"
INVALID_EXIT = """machine: Example
version: 1.0.0
states:
  - {name: Start, type: initial}
  - {name: Done, type: final}
transitions:
  - {src: Start, tgt: Done}
  - {src: Done, tgt: Start}
"""
COMPOSITE = """machine: Example
version: 1.0.0
states:
  - {name: Start, type: initial}
  - name: Group
    type: composite
    substates: [{name: Begin, type: initial}]
  - {name: Outside}
transitions:
  - {src: Start, tgt: Group}
  - {src: Group, tgt: Outside}
  - {src: Group, tgt: Begin}
"""


@pytest.mark.parametrize(
    ("default", "override", "personal", "ordinary", "enforced"),
    [
        ("disable", "enforce", False, False, False),
        ("enforce", "disable", True, True, True),
        ("disable", "inherit", True, True, False),
        ("enforce", "inherit", False, True, True),
    ],
)
def test_policy_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, default: str, override: str, personal: bool, ordinary: bool, enforced: bool
) -> None:
    """An explicit decision always wins and inheritance depends on the operation."""
    preferences = tmp_path / "preferences.json"
    monkeypatch.setattr(SMALPersistence, "DEFAULT_PATH", preferences)
    user = SMALPersistence()
    user.rules[RULE] = personal
    user.corrections[HIDE_EXIT] = personal
    user.save(preferences)
    before = preferences.read_bytes()
    manifest = tmp_path / "test.smalws"
    manifest.write_text(
        HEADER
        + f"""settings:
  rules:
    default: {default}
    overrides: {{{RULE}: {override}}}
  corrections:
    default: {default}
    overrides: {{{HIDE_EXIT}: {override}}}
"""
    )
    path = tmp_path / "example.smal"
    path.write_text(INVALID_EXIT)
    runtime = create_runtime(workspace=manifest)
    for flag, expected in [(False, ordinary), (True, enforced)]:
        response = validate(runtime, ValidateArgs(file=path, enforce_rules=flag))
        assert response.ok == expected
        assert (HIDE_EXIT in runtime.machine_checks(inherit=flag).corrections) != expected
    assert preferences.read_bytes() == before
    assert path.read_text() == INVALID_EXIT


def test_frontends(tmp_path: Path) -> None:
    """Enforced rules reject both default-machine loading and ordinary validation."""
    (tmp_path / "example.smal").write_text(INVALID_EXIT)
    (tmp_path / "test.smalws").write_text(
        HEADER
        + """resources: {machines: [example.smal]}
settings:
  machine: example.smal
  rules: {default: enforce}
"""
    )
    cli = run_smal(tmp_path, "--format", "json", "validate", "example.smal")
    assert cli.returncode == 1
    assert "Cannot load default machine" in cli.stderr
    failure = json.loads(cli.stdout)
    assert "Final or Terminal" in failure["diagnostics"][0]["message"]
    session = run_smal(tmp_path, "--format", "json", "repl", script="validate example.smal\nvalidate -e example.smal\nexit\n")
    assert [json.loads(line) for line in session.stdout.splitlines() if line.startswith("{")] == [failure, failure]
    assert run_smal(tmp_path, "--no-workspace", "validate", "example.smal").returncode == 0


def test_disabled_checks_and_schema(tmp_path: Path) -> None:
    """Disabling optional checks cannot bypass structural validation."""
    (tmp_path / "test.smalws").write_text(HEADER + "settings: {rules: {default: disable}, corrections: {default: disable}}")
    path = tmp_path / "example.smal"
    path.write_text(INVALID_EXIT)
    assert run_smal(tmp_path, "validate", "-e", path.name).returncode == 0
    path.write_text("{}")
    assert run_smal(tmp_path, "validate", path.name).returncode == 1


def test_diagram_corrections(tmp_path: Path) -> None:
    """Apply each diagram correction independently without mutating cached models or source files."""
    path = tmp_path / "example.smal"
    path.write_text(COMPOSITE)
    manifest = tmp_path / "test.smalws"
    manifest.write_text(
        HEADER
        + f"""resources: {{machines: [example.smal]}}
settings:
  machine: example.smal
  rules: {{default: disable}}
  corrections: {{default: enforce, overrides: {{{HIDE_INITIAL}: disable}}}}
"""
    )
    runtime = create_runtime(workspace=manifest)
    machine = runtime.active_machine
    assert machine is not None, runtime.warnings
    assert [t.graphable for t in machine.transitions] == [True, False, True]
    assert "Begin --> Outside" not in render_mermaid_diagram(machine)
    runtime.manifest.settings.corrections.overrides = {HIDE_EXIT: "disable"}
    other = runtime.cached_machine(machine, None)
    assert [t.graphable for t in other.transitions] == [True, True, False]
    assert "Begin --> Outside" in render_mermaid_diagram(other)
    assert not machine.transitions[1].graphable
    assert path.read_text() == COMPOSITE


def test_cached_machine_policy(tmp_path: Path) -> None:
    """An earlier permissive session cannot bypass a later workspace's enforced rule."""
    (tmp_path / "example.smal").write_text(INVALID_EXIT)
    initial = run_smal(tmp_path, "repl", script=f"rules disable {RULE}\nmachine load example.smal\nexit\n")
    assert "Successfully loaded" in initial.stdout, initial.stderr
    (tmp_path / "project.smalws").write_text(HEADER + "settings: {rules: {default: enforce}}")
    session = run_smal(tmp_path, "repl", script="machine switch Example\nrules list\nexit\n")
    assert "Cannot transition out" in session.stdout, session.stderr
    assert "Workspace" in session.stdout
    assert run_smal(tmp_path, "--no-workspace", "validate", "-e", "example.smal").returncode == 0


def test_explicit_preference_changes(tmp_path: Path) -> None:
    """The REPL explains why changing a personal preference cannot disable a workspace check."""
    (tmp_path / "test.smalws").write_text(HEADER + "settings: {rules: {default: enforce}, corrections: {default: disable}}")
    (tmp_path / "example.smal").write_text(INVALID_EXIT)
    result = run_smal(tmp_path, "repl", script=f"rules disable {RULE}\ncorrections enable all\nvalidate example.smal\nexit\n")
    assert result.stdout.count("Workspace policy still takes precedence") == 2
    assert "Cannot transition out" in result.stdout
