"""Exercise trace capture and replay through the public CLI."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from smal.cli.app import app

ROOT = Path(__file__).parents[1]
COUNTER = ROOT / "examples/counter/counter.smal"
FIXTURES = ROOT / "tests/fixtures/exploration"


def invoke(*args):
    """Invoke the CLI with paths and arguments as shell tokens."""
    return CliRunner().invoke(app, list(map(str, args)))


@pytest.mark.parametrize("name", ["counter", "turnstile", "traffic_light", "review"])
def test_round_trip(tmp_path, name):
    """Check hand-authored YAML, JSON Lines, refusals and ordered action arguments."""
    folder = ROOT / "examples" / name
    machine = folder / f"{name}.smal"
    expected = invoke("replay", machine, folder / "trace.yaml")
    assert expected.exit_code == 0, expected.output
    events = [json.loads(line)["input"] for line in expected.stdout.splitlines()]
    saved = tmp_path / "nested" / "trace.jsonl"
    captured = invoke("simulate", machine, *events, "--save-trace", saved)
    assert captured.exit_code == 0
    assert saved.read_text() == captured.stdout == expected.stdout
    replayed = invoke("replay", machine, saved)
    assert replayed.exit_code == 0
    assert replayed.stdout == captured.stdout


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("context", {"count": True}),
        ("effects", [["display", 0]]),
        ("state", "Other"),
        ("result", "refused"),
    ],
)
def test_first_difference(tmp_path, field, value):
    """Compare typed values, even when Python would consider them equal."""
    saved = tmp_path / "trace.jsonl"
    lines = invoke("simulate", COUNTER, "reset", "increment", "reset").stdout.splitlines()
    lines[1] = json.dumps({**json.loads(lines[1]), field: value})
    saved.write_text("\n".join(lines))
    result = invoke("replay", COUNTER, saved)
    assert result.exit_code == 1
    assert f"Step 2 (increment), {field}" in result.stderr
    assert len(result.stdout.splitlines()) == 2


@pytest.mark.parametrize("bad", ["", "{}", "oops", '{"format":"unknown"}'])
def test_invalid_trace(tmp_path, bad):
    """Malformed traces and unreadable paths are input errors."""
    path = tmp_path / "trace"
    path.write_text(bad)
    result = invoke("replay", COUNTER, path)
    assert result.exit_code == 2 and not result.stdout


def test_validate_before_output(tmp_path):
    """Reject typos and invalid effects before replaying valid rows."""
    path = tmp_path / "trace"
    line = invoke("simulate", COUNTER, "increment").stdout
    for change in [{"input": "typo"}, {"effects": [[]]}, {"context": None}]:
        path.write_text(line + json.dumps({**json.loads(line), **change}))
        result = invoke("replay", COUNTER, path)
        assert result.exit_code == 2 and not result.stdout


@pytest.mark.parametrize("command", ["check", "verify"])
@pytest.mark.parametrize(
    ("name", "event", "error"),
    [("invariant", "deliver", "Invariant"), ("deadlock", "shortcut", "Deadlock")],
)
def test_counterexample(tmp_path, command, name, event, error):
    """Replay the shortest path and independently check the endpoint."""
    path = tmp_path / "failure.json"
    machine = FIXTURES / f"{name}.smal"
    result = invoke(command, machine, "--save-counterexample", path)
    assert result.exit_code == 1 and "smal replay" in result.stdout
    assert json.loads(path.read_text())["events"] == [event]
    replay = invoke("replay", machine, path)
    assert replay.exit_code == 1 and error in replay.stderr.splitlines()[-1]
    assert json.loads(replay.stdout)["input"] == event
    assert invoke("replay", COUNTER, path).exit_code == 2


def test_initial_failure_and_fix(tmp_path):
    """Represent a zero-event failure and recheck it after a model edit."""
    machine = tmp_path / "counter.smal"
    machine.write_text(COUNTER.read_text() + "\ninvariants: {positive: count > 0}\n")
    path = tmp_path / "failure.json"
    assert invoke("check", machine, "--save-counterexample", path).exit_code == 1
    assert json.loads(path.read_text())["events"] == []
    replay = invoke("replay", machine, path)
    assert replay.exit_code == 1 and not replay.stdout
    assert invoke("replay", COUNTER, path).exit_code == 0


def test_output_protection(tmp_path):
    """Leave inputs, symlinks and prior captures intact on failure or no witness."""
    path = tmp_path / "saved"
    path.write_text("original")
    link = tmp_path / "link"
    link.symlink_to(path)
    machine = tmp_path / "machine.smal"
    machine.write_text(COUNTER.read_text())
    for output in [machine, link]:
        assert invoke("simulate", machine, "reset", "-o", output).exit_code == 2
    assert invoke("simulate", machine, "typo", "-o", path).exit_code == 2
    assert invoke("check", machine, "--save-counterexample", path).exit_code == 0
    assert (
        invoke("check", machine, "--max-dispatches", 1, "--save-counterexample", path).exit_code
        == 3
    )
    assert machine.read_text() == COUNTER.read_text()
    assert path.read_text() == "original" and link.is_symlink()


def test_range_failure(tmp_path, monkeypatch):
    """Keep the failing input even when the interpreter cannot produce its row."""
    from smal import Machine
    from smal.cli.commands import check, replay
    from smal.core.semantics import lower

    source = tmp_path / "risk.smal"
    source.write_text(COUNTER.read_text().replace("guard: count < LIMIT", "guard: true"))
    machine = lower(Machine.from_file(source), search_limit=1)
    for module in (check, replay):
        monkeypatch.setattr(module, "load_machine", lambda path: machine)
    path = tmp_path / "failure.json"
    assert invoke("check", source, "--save-counterexample", path).exit_code == 1
    assert json.loads(path.read_text())["events"] == ["increment"] * 3
    result = invoke("replay", source, path)
    assert result.exit_code == 1 and "outside" in result.stderr
    assert len(result.stdout.splitlines()) == 2
