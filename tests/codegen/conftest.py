"""Compile and run C11 test harnesses."""

import shutil
import subprocess

import pytest


@pytest.fixture
def compile_and_run(tmp_path):
    """Build a harness with optional compiler inputs in an isolated directory."""
    compiler = shutil.which("cc") or shutil.which("gcc")
    if not compiler:
        pytest.skip("C11 compiler unavailable")

    def run(source, *inputs):
        program = tmp_path / "probe.c"
        program.write_text(source, encoding="utf-8")
        executable = tmp_path / "probe"
        subprocess.run(
            [
                compiler,
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wconversion",
                "-Wsign-compare",
                "-pedantic",
                program,
                *inputs,
                "-o",
                executable,
            ],
            check=True,
        )
        subprocess.run([executable], check=True)

    return run
