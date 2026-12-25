"""End-to-end checks of the installed validation command."""

import subprocess
import sys
from pathlib import Path

import pytest

from smal.core.validation import validate_file

ROOT = Path(__file__).parents[1]
INVALID = ROOT / "tests/fixtures/invalid"
COMMAND = Path(sys.executable).with_name("smal.exe" if sys.platform == "win32" else "smal")


def run_validate(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Invoke the package entry point with a predictable working directory."""
    return subprocess.run(
        [COMMAND, "validate", *args], cwd=directory, capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("name", ["turnstile", "counter", "review", "traffic_light"])
def test_examples(name: str) -> None:
    """Check all reference machines through the installed CLI."""
    result = run_validate(ROOT / "examples" / name, f"{name}.smal")
    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == f"{name}.smal: structure, expressions and semantics valid\n"


@pytest.mark.parametrize("name", ["duplicate", "structure", "expressions", "overlap"])
def test_golden_diagnostics(name: str) -> None:
    """Compare complete diagnostics with reviewed source locations and ordering."""
    result = run_validate(INVALID, f"{name}.smal")
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == (INVALID / f"{name}.stderr").read_text(encoding="utf-8")


def test_usage_errors(tmp_path: Path) -> None:
    """Keep usage and filesystem errors separate from invalid machine definitions."""
    assert run_validate(tmp_path).returncode == 2
    result = run_validate(tmp_path, "absent.smal")
    assert result.returncode == 2
    assert result.stderr.startswith("absent.smal: ")
    assert "Traceback" not in result.stderr


def test_missing_root_fields(tmp_path: Path) -> None:
    """Report missing fields on the parent mapping and locate other invalid fields."""
    path = tmp_path / "incomplete.smal"
    path.write_text("events: []\nstates: {Ready: {}}\n", encoding="utf-8")
    diagnostics = validate_file(path)
    assert [d.code for d in diagnostics] == ["SMAL1201", "SMAL1201", "SMAL1203", "SMAL1201"]
    assert diagnostics[-1].span.start.line == 2
    assert "transitions" in diagnostics[-1].message
