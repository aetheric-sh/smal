"""End-to-end checks for the installed C generation command."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
COUNTER = ROOT / "examples/counter/counter.smal"
COMMAND = Path(sys.executable).with_name("smal.exe" if sys.platform == "win32" else "smal")


def _generate(directory, *args, machine=COUNTER):
    return subprocess.run(
        [COMMAND, "generate", machine, "--output", directory, *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_generate(tmp_path):
    """Create nested directories and allow repeat builds without rewriting files."""
    output = tmp_path / "build/generated"
    header = output / "counter.h"
    source = output / "counter.c"
    first = _generate(output)
    assert first.returncode == 0
    assert first.stderr == ""
    assert first.stdout.splitlines() == [str(header), str(source)]
    assert b"counter_dispatch(" in header.read_bytes()
    assert b'#include "counter.h"' in source.read_bytes()
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (header, source)]
    assert _generate(output).returncode == 0
    assert before == [(p.read_bytes(), p.stat().st_mtime_ns) for p in (header, source)]


def test_conflict_and_force(tmp_path):
    """A conflict on the second path must also prevent writing the first."""
    source = tmp_path / "counter.c"
    source.write_text("hand-written")
    result = _generate(tmp_path)
    assert result.returncode == 2
    assert "--force" in result.stderr and not result.stdout
    assert source.read_text() == "hand-written"
    header = tmp_path / "counter.h"
    assert not header.exists()
    assert _generate(tmp_path, "--prefix", "device", "--force").returncode == 0
    assert "device_dispatch(" in header.read_text()
    assert "device_dispatch(" in source.read_text()


def test_protected_paths(tmp_path):
    """Even forced generation must preserve the input machine and directories."""
    source = tmp_path / "counter.c"
    source.write_bytes(COUNTER.read_bytes())
    result = _generate(tmp_path, "--force", machine=source)
    assert result.returncode == 2 and "input machine" in result.stderr
    assert source.read_bytes() == COUNTER.read_bytes()
    (tmp_path / "counter.h").mkdir()
    result = _generate(tmp_path, "--force")
    assert result.returncode == 2 and "regular output file" in result.stderr


def test_invalid_inputs(tmp_path):
    """Report argument, semantic and target errors before creating any outputs."""
    output = tmp_path / "out"
    result = _generate(output, "--prefix", "9bad")
    assert result.returncode == 2 and "C prefix" in result.stderr
    result = _generate(output, machine=ROOT / "tests/fixtures/invalid/overlap.smal")
    assert result.returncode == 1 and "overlap.smal" in result.stderr
    machine = tmp_path / "wide.smal"
    machine.write_text("""machine: Wide
initial: Ready
events: [tick]
context:
  x: {type: int, min: 0, max: 18446744073709551616, initial: 0}
states:
  Ready:
    transitions: [{on: tick}]
""")
    result = _generate(output, machine=machine)
    assert result.returncode == 1
    assert "SMAL3001" in result.stderr and "wide.smal:5" in result.stderr
    assert not output.exists()


def test_table_generation(tmp_path):
    """Keep prefix overrides, filenames and overwrite safeguards across strategies."""
    assert _generate(tmp_path, "--prefix", "device").returncode == 0
    header = tmp_path / "counter.h"
    original = header.read_bytes()
    source = tmp_path / "counter.c"
    assert ".event = DEVICE_EVENT_RESET," in source.read_text()
    assert b"typedef struct device_display_args_t {" in original
    assert source.read_text().count("static bool device_effects_display(") == 1
    options = ("--prefix", "device", "--dispatch", "matrix")
    assert _generate(tmp_path, *options).returncode == 2
    assert _generate(tmp_path, *options, "--force").returncode == 0
    assert header.read_bytes() == original
    assert "[DEVICE_STATE_READY][DEVICE_EVENT_RESET]" in (tmp_path / "counter.c").read_text()
    assert _generate(tmp_path, *options).returncode == 0
    assert _generate(tmp_path, "--dispatch", "invalid").returncode == 2
