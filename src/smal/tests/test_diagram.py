"""Bundled Mermaid generation through both command frontends."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from smal.core.context import create_runtime
from smal.plugins.bundled.state_machines.diagram import DIAGRAM, DiagramArgs, diagram
from smal.tests.test_commands import MACHINE, run_smal
from smal.tests.test_discovery import HEADER


def test_diagram_frontends(tmp_path: Path) -> None:
    """Generate identical Markdown from a workspace name, file and active machine."""
    (tmp_path / "machine.smal").write_text(MACHINE)
    (tmp_path / "demo.smalws").write_text(HEADER + "resources: {machines: [machine.smal]}\nsettings: {machine: machine.smal}\n")
    args = ("--format", "json", "diagram", "out", "-r", "tb", "-t")
    result = run_smal(tmp_path, *args, "-m", "Test")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["data"] == {"file": str(Path("out") / "test_diagram.md"), "opened": False}
    path = tmp_path / "out/test_diagram.md"
    markdown = path.read_text()
    assert all(value in markdown for value in ("```mermaid", "title: Test", "direction TB", "## Transition actions"))
    path.write_text("keep")
    duplicate = run_smal(tmp_path, *args)
    assert duplicate.returncode == 1
    assert "--force" in json.loads(duplicate.stdout)["diagnostics"][0]["message"]
    assert path.read_text() == "keep"
    session = run_smal(tmp_path, "--format", "json", "repl", script="diagram out -r tb -t -f\nexit\n")
    assert result.stdout.strip() in session.stdout
    assert path.read_text() == markdown
    standalone = run_smal(tmp_path, "--no-workspace", "diagram", "out", "--machine", "machine.smal", "--force")
    assert standalone.returncode == 0, standalone.stderr
    assert "direction LR" in path.read_text()
    assert "title: Test" not in path.read_text()


def test_diagram_errors(tmp_path: Path) -> None:
    """Report selection and parsing errors before creating output directories."""
    (tmp_path / "bad.smal").write_text("states: [")
    for options in ((), ("-m", "missing"), ("-m", "bad.smal")):
        result = run_smal(tmp_path, "--format", "json", "diagram", "out", *options)
        assert result.returncode == 1
        assert json.loads(result.stdout)["diagnostics"][0]["severity"] == "error"
    assert not (tmp_path / "out").exists()


def test_diagram_open_failure(tmp_path: Path) -> None:
    """Report the saved diagram even if the external viewer fails."""
    runtime = create_runtime()
    assert runtime.commands.resolve("diagram") is DIAGRAM
    source = tmp_path / "machine.smal"
    source.write_text(MACHINE)
    with patch("smal.plugins.bundled.state_machines.diagram._open_document", side_effect=OSError("viewer unavailable")) as viewer:
        result = diagram(runtime, DiagramArgs(output_dir=tmp_path, machine=str(source), open=True))
    viewer.assert_called_once_with(tmp_path / "test_diagram.md")
    assert not result.ok
    assert result.data.file == tmp_path / "test_diagram.md"
    assert result.data.file.is_file()
    assert not result.data.opened
    assert "viewer unavailable" in result.diagnostics[0].message
    assert runtime.active_machine is None
