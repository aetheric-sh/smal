"""Smoke tests for the installed SMAL package."""

import subprocess
import sys
import tomllib
from importlib.metadata import version
from pathlib import Path

import smal


def test_package_version() -> None:
    """Check the installed package against the project metadata."""
    project = Path(__file__).parents[1] / "pyproject.toml"
    assert smal.__name__ == "smal"
    assert (
        version("smal-lang")
        == tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]
    )


def test_console_script() -> None:
    """Exercise the installed entry point and its exit codes."""
    command = Path(sys.executable).with_name("smal.exe" if sys.platform == "win32" else "smal")
    for args in ([], ["--help"], ["--version"]):
        result = subprocess.run([command, *args], capture_output=True, text=True, check=True)
        if args == ["--version"]:
            assert result.stdout.strip() == f"smal {version('smal-lang')}"
        else:
            assert "State Machine Abstraction Language" in result.stdout
            assert "--version" in result.stdout
    invalid = subprocess.run([command, "--unknown"], capture_output=True, text=True, check=False)
    assert invalid.returncode == 2
    assert "--unknown" in invalid.stderr
