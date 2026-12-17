"""Workspace resource discovery and resolution through both frontends."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from smal.core.context import create_runtime
from smal.tests.test_commands import MACHINE, run_smal
from smal.tests.test_discovery import HEADER

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Create a workspace with recursive, overlapping and explicit declarations."""
    root = tmp_path / "project"
    for directory in ("machines/nested", "scripts", "templates", "work"):
        (root / directory).mkdir(parents=True)
    (root / "machines/nested/other.smal").write_text(MACHINE.replace("Test", "Other"))
    (root / "machines/main.smal").write_text(MACHINE)
    (root / "undeclared.smal").write_text(MACHINE)
    (root / "scripts/status.smalscr").write_text("name: CheckStatus\ncmds: [{cmd: status}]\n")
    (root / "scripts/never.py").write_text("from pathlib import Path\nPath('executed').touch()")
    (root / "templates/name.txt.j2").write_text("{{ machine.name }}")
    manifest = root / "demo.smalws"
    manifest.write_text(
        HEADER
        + """resources:
  machines: ["machines/**/*.smal", "machines/main.smal"]
  scripts: ["scripts/*"]
  templates: ["templates/name.txt.j2"]
settings:
  machine: machines/main.smal
"""
    )
    return manifest


def test_index(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Index once at activation and isolate runtime state from the caller's directory."""
    root = project.parent
    monkeypatch.chdir(root / "work")
    runtime = create_runtime(workspace=project)
    assert not runtime.warnings
    assert list(runtime.resources.machines) == ["machines/main.smal", "machines/nested/other.smal"]
    assert runtime.resources.machine_path("Other") == root / "machines/nested/other.smal"
    assert runtime.active_machine.name == "Test"
    assert list(runtime.resources.scripts) == ["scripts/never.py", "scripts/status.smalscr"]
    assert not (root / "work/executed").exists()
    assert not create_runtime().resources.machines
    (root / "machines/new.smal").write_text(MACHINE)
    assert "machines/new.smal" not in runtime.resources.machines
    with pytest.raises(ValueError, match="Ambiguous machine"):
        create_runtime(workspace=project).resources.machine_path("Test")


def test_resource_warnings(project: Path) -> None:
    """A missing default, broken pattern or escaping symlink leaves good entries available."""
    root = project.parent
    (root / "machines/escape.smal").symlink_to(root.parent / "outside.smal")
    (root.parent / "outside.smal").write_text(MACHINE)
    (root / "machines/main.smal").unlink()
    result = run_smal(root, "--format", "json", "resources", "list", "machines")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["data"]["resources"] == {"machines": ["machines/nested/other.smal"]}
    assert "outside workspace" in result.stderr
    assert "No machines matched" in result.stderr
    assert "Default machine" in result.stderr
    assert create_runtime(workspace=project).active_machine is None


def test_bad_default(project: Path) -> None:
    """Malformed machine content does not block another machine's lookup."""
    (project.parent / "machines/main.smal").write_text("{")
    runtime = create_runtime(workspace=project)
    assert runtime.active_machine is None
    assert "Cannot load default machine" in runtime.warnings[0]
    assert runtime.resources.machine_path("Other") is not None


def test_cli_resources(project: Path) -> None:
    """Resolve IDs from a nested working directory and preserve explicit local inputs."""
    work = project.parent / "work"
    for name in ("machines/main.smal", "templates/name.txt.j2", "../undeclared.smal"):
        result = run_smal(work, "validate", name)
        assert result.returncode == 0, result.stderr
    (work / "machines").mkdir()
    (work / "machines/main.smal").write_text("{}")
    assert run_smal(work, "validate", "machines/main.smal").returncode == 1
    standalone = run_smal(work, "--no-workspace", "resources", "list")
    assert "No matching" in standalone.stdout


def test_repl_resources(project: Path) -> None:
    """Use discovered files directly without populating the user's machine cache."""
    work = project.parent / "work"
    session = run_smal(
        work,
        "repl",
        script=(
            "resources list scripts\nscript view scripts/status.smalscr\ndiagram diagrams\n"
            "machine switch machines/nested/other.smal\ncode generate templates/name.txt.j2 -o generated\nexit\n"
        ),
    )
    assert session.returncode == 0, session.stderr
    assert "scripts/status.smalscr" in session.stdout
    assert "CheckStatus" in session.stdout
    assert (work / "diagrams/test_diagram.md").exists(), session.stdout
    assert any(path.read_text().strip() == "Other" for path in (work / "generated").iterdir()), session.stdout
    assert not (work / "executed").exists()


def test_turnstile_resources(tmp_path: Path) -> None:
    """Run the bundled example script and render its template from another directory."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[3] / "examples"
    result = run_smal(
        tmp_path,
        "--workspace",
        str(root),
        "--trust-plugin",
        str(root / "turnstile_driver.py"),
        "repl",
        script="connect bench\nscript run scripts/cycle.smalscr\ndebug run\ndisconnect\ncode generate templates/summary.txt.j2\nexit\n",
    )
    assert result.returncode == 0, result.stderr
    assert "CoinInserted" in result.stdout
    assert "PersonPassed" in result.stdout
    assert "Turnstile (1.0.0)" in (tmp_path / "generated/summary.txt").read_text()
