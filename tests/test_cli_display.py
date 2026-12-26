"""Exercise the installed Typer commands in a terminal and through pipes."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
COMMAND = Path(sys.executable).with_name("smal.exe" if sys.platform == "win32" else "smal")
COUNTER = "examples/counter/counter.smal"


def _env(**overrides):
    env = os.environ.copy()
    for name in ("CI", "GITHUB_ACTIONS", "NO_COLOR", "FORCE_COLOR", "PY_COLORS"):
        env.pop(name, None)
    return dict(env, TERM="xterm-256color", COLUMNS="100", **overrides)


def _terminal(*args, **env):
    if not hasattr(os, "openpty"):
        pytest.skip("Pseudo-terminal unavailable")
    master, slave = os.openpty()
    try:
        result = subprocess.run(
            [COMMAND, *args],
            cwd=ROOT,
            env=_env(**env),
            stdout=slave,
            stderr=slave,
            timeout=10,
        )
        os.set_blocking(master, False)
        data = bytearray()
        while True:
            try:
                data.extend(os.read(master, 4096))
            except BlockingIOError:
                break
        return result.returncode, data.decode().replace("\r\n", "\n")
    finally:
        os.close(slave)
        os.close(master)


def test_interactive():
    """Render Rich help, progress, tables and literal diagnostic text."""
    code, help_text = _terminal("--help")
    assert code == 0 and "\x1b[" in help_text
    for command in ("check", "diagram", "generate", "validate", "verify", "simulate", "analyze"):
        assert command in help_text
    code, output = _terminal("check", COUNTER)
    assert code == 0
    assert "Exploring reachable configurations" in output
    assert "State space" in output and "│" in output and "PASS" in output
    code, diagnostic = _terminal("validate", "tests/fixtures/invalid/overlap.smal")
    assert code == 1 and "\x1b[" in diagnostic and "error[SMAL2105]" in diagnostic
    code, diagnostic = _terminal("validate", "[red]absent.smal")
    assert code == 2 and "[red]absent.smal" in diagnostic


@pytest.mark.parametrize(
    "env",
    [
        {"NO_COLOR": "1"},
        {"CI": "true"},
        {"GITHUB_ACTIONS": "true"},
        {"NO_COLOR": "", "FORCE_COLOR": "1"},
    ],
)
def test_plain_terminal(env):
    """Suppress styling and transient progress in CI and color-disabled terminals."""
    code, output = _terminal("check", COUNTER, **env)
    assert code == 0 and output.endswith("PASS\n")
    assert "\x1b" not in output and "Exploring" not in output
    assert "Configuration bound: 3\n" in output
    code, help_text = _terminal("check", "-h", **env)
    assert code == 0 and "--max-configurations" in help_text
    assert "\x1b" not in help_text


def test_json_lines():
    """Simulation stdout is identical on a terminal and through a pipe."""
    args = ["simulate", COUNTER, "increment", "reset"]
    code, output = _terminal(*args)
    assert code == 0
    run = subprocess.run(
        [COMMAND, *args],
        cwd=ROOT,
        env=_env(FORCE_COLOR="1"),
        text=True,
        capture_output=True,
        check=True,
    )
    assert not run.stderr and output == run.stdout
    assert [json.loads(line)["input"] for line in output.splitlines()] == ["increment", "reset"]


def test_redirected():
    """Pipes keep scriptable output even under forced color."""
    run = subprocess.run(
        [COMMAND, "check", COUNTER],
        cwd=ROOT,
        env=_env(FORCE_COLOR="1"),
        text=True,
        capture_output=True,
        check=True,
    )
    assert not run.stderr and "\x1b" not in run.stdout
    assert run.stdout.endswith("  decrement: 3\n  increment: 3\n  reset: 3\nPASS\n")
    for args in (
        ["simulate", COUNTER],
        ["generate", COUNTER],
        ["check", COUNTER, "--timeout", "0"],
    ):
        result = subprocess.run(
            [COMMAND, *args], cwd=ROOT, env=_env(), text=True, capture_output=True
        )
        assert result.returncode == 2
        assert not result.stdout and "Usage:" in result.stderr


def test_report_terminal():
    """Only the human-readable terminal report gets Rich markup and progress."""
    code, output = _terminal("report", COUNTER, "--max-dispatches", "1")
    assert code == 3 and "\x1b[" in output and "Overall  INCONCLUSIVE" in output
    code, output = _terminal("report", COUNTER, "--format", "json", "--max-dispatches", "1")
    assert code == 3 and "\x1b" not in output
    assert json.loads(output)["status"] == "INCONCLUSIVE"
