"""Check the installed simulator against hand-authored observations."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from ruamel.yaml import YAML

ROOT = Path(__file__).parents[1]
COMMAND = Path(sys.executable).with_name("smal.exe" if sys.platform == "win32" else "smal")


def run(path: Path, *events: str) -> subprocess.CompletedProcess[str]:
    """Invoke the installed subcommand without a shell."""
    return subprocess.run(
        [COMMAND, "simulate", path, *events], capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("name", ["counter", "turnstile", "review", "traffic_light"])
def test_trace(name: str) -> None:
    """Compare every input, verdict, state, full context and ordered effect list."""
    folder = ROOT / "examples" / name
    expected = YAML(typ="safe", pure=True).load(folder / "trace.yaml")
    result = run(folder / f"{name}.smal", *(row["input"] for row in expected))
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert [json.loads(line) for line in result.stdout.splitlines()] == expected


def test_unknown_event() -> None:
    """Detect a later typo before printing partial output."""
    result = run(ROOT / "examples/counter/counter.smal", "increment", "invalid")
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Unknown event 'invalid'" in result.stderr


def test_invalid_machine() -> None:
    """Share the validator's diagnostics."""
    result = run(ROOT / "tests/fixtures/invalid/overlap.smal", "tick")
    assert result.returncode == 1
    assert result.stdout == ""
    assert "SMAL2105" in result.stderr
