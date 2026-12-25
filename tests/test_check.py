"""Installed state-space commands and exit status contracts."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
FIXTURES = ROOT / "tests/fixtures/exploration"
COMMAND = Path(sys.executable).with_name("smal.exe" if sys.platform == "win32" else "smal")


def run(*args: str) -> subprocess.CompletedProcess[str]:
    """Capture the installed entry point in the fixture directory."""
    return subprocess.run(
        [COMMAND, *args], cwd=FIXTURES, capture_output=True, text=True, check=False
    )


def test_bounds_before_exploration() -> None:
    """Report the same bounds for both commands."""
    analysis = run("analyze", "counter.smal")
    assert analysis.returncode == 0
    assert "Domain count: 4" in analysis.stdout
    assert "Configuration bound: 8" in analysis.stdout
    result = run("check", "counter.smal")
    assert result.returncode == 0
    assert result.stdout.startswith(analysis.stdout)
    assert "Reachable configurations: 4\nDispatches: 8" in result.stdout
    assert result.stdout.endswith("PASS\n")


def test_check_exit_codes() -> None:
    """Distinguish a counterexample from a usage error or budget exhaustion."""
    failed = run("check", "deadlock.smal")
    assert failed.returncode == 1
    assert "Replay: smal simulate deadlock.smal shortcut" in failed.stdout
    limited = run("check", "counter.smal", "--max-dispatches", "2")
    assert limited.returncode == 3
    assert "INCONCLUSIVE" in limited.stdout
    assert run("check", "counter.smal", "--max-configurations", "0").returncode == 2


def test_initial_failure(tmp_path: Path) -> None:
    """Describe failures needing no replay events."""
    source = (FIXTURES / "invariant.smal").read_text()
    path = tmp_path / "initial.smal"
    path.write_text(source.replace("not sent or paid", "false"))
    result = run("check", str(path))
    assert result.returncode == 1
    assert "no inputs" in result.stdout
