"""Debugger acceptance tests from reference execution through compiled device bytes."""

import os
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from smal import Machine
from smal.cli.app import app
from smal.codegen.c import CBackend, COptions, DispatchStrategy
from smal.core.exploration import Status
from smal.core.interpreter import simulate
from smal.core.semantics import lower
from smal.debug.capture import decode
from smal.debug.compare import compare
from smal.debug.format import Level
from smal.debug.session import Session
from smal.verification import verify
from smal.verification.runner import STRICT

PATH = Path(__file__).parents[1] / "examples/counter/counter.smal"
COUNTER = lower(Machine.from_file(PATH))
CC = os.getenv("CC", "cc")
compiler = pytest.mark.skipif(not shutil.which(CC), reason="C compiler unavailable")


def test_observer():
    """Only guards reached in canonical order appear, including the fallback."""
    machine = lower(
        Machine.from_yaml("""
machine: Toggle
initial: Ready
events: [tick]
context:
  flag: {type: bool, initial: false}
states:
  Ready:
    transitions:
      - {on: tick, guard: flag, update: {flag: false}}
      - {on: tick, guard: else, update: {flag: true}}
""")
    )
    seen = []
    events = ["tick", "tick"]
    assert list(simulate(machine, events, observer=seen.append)) == list(simulate(machine, events))
    assert [o.guards for o in seen] == [((0, False), (1, True)), ((0, True),)]
    assert [o.selected for o in seen] == [1, 0]
    assert seen[0].changes == (("flag", True),)


def test_navigation(tmp_path):
    """An edited recording contains only the active branch and replays normally."""
    runner = CliRunner()
    recording = tmp_path / "run.jsonl"
    branch = tmp_path / "branch.jsonl"
    assert (
        runner.invoke(
            app, ["simulate", str(PATH), *(["increment"] * 3), "-o", str(recording)]
        ).exit_code
        == 0
    )
    result = runner.invoke(
        app,
        ["debug", str(PATH), "--trace", str(recording), "--save-trace", str(branch)],
        input="step\ncontinue\nexplain\nback\nsend reset\nhistory\ncontext\nquit\n",
    )
    assert result.exit_code == 0, result.output
    assert "count < LIMIT → false" in result.output and "count stayed at 2" in result.output
    assert "Step 3   Ready + reset → accepted" in result.output
    replay = runner.invoke(app, ["replay", str(PATH), str(branch)])
    assert replay.exit_code == 0 and replay.output == branch.read_text()
    session = Session(COUNTER, ["increment", "reset", "increment"])
    session.breakpoints.add("reset")
    session.advance(continuous=True)
    assert len(session.history) == 2
    session.reset()
    session.watches.add("count")
    session.advance(continuous=True)
    assert len(session.history) == 1


@compiler
@pytest.mark.parametrize("strategy", DispatchStrategy)
@pytest.mark.parametrize("level", Level)
def test_equivalence(strategy, level):
    """Check every reachable pair in strict C and sanitized C."""
    backend = CBackend(COptions(dispatch=strategy, trace=level))
    result = verify(COUNTER, backend=backend)
    assert result.status == Status.PASS, result.reason
    if level == Level.OFF:
        assert all("_trace" not in f.content for f in backend.generate(COUNTER))


def words(*values):
    """Build fixed wire vectors independently of the production decoder."""
    return struct.pack(f"<{len(values)}Q", *values)


HEADER = (
    words(104, 1, 0)
    + b"SMALDBG\0"
    + words(1, 3)
    + bytes.fromhex("05df7b24f2719ca056dc572efb92f712f4f1076018ec363c1c9285f811180cc8")
    + words(1000, 0, 0)
)
FIRST = words(144, 2, 1, 1, 0, 0, 0, 2, 1, 0, 1, 0, 0, 1, 3, 1, 0, 1)
CHECKPOINT = words(40, 3, 2, 0, 1)
SECOND = words(144, 2, 3, 1, 0, 0, 0, 2, 1, 0, 2, 0, 0, 1, 3, 1, 0, 2)
END = words(24, 4, 4)
RUN = HEADER + FIRST + CHECKPOINT + SECOND + END


@compiler
def test_compiled_capture(tmp_path):
    """Compare fixed bytes and verify the ring retains the two newest records."""
    for artifact in CBackend(COptions(trace="full")).generate(COUNTER):
        (tmp_path / artifact.path).write_text(artifact.content)
    (tmp_path / "main.c").write_text("""
#include "counter.h"
#include <stdio.h>
#include <assert.h>
static void sink(void *user, const uint8_t *data, size_t size) {
    counter_ring_write(user, data, size);
    assert(fwrite(data,1,size,stdout)==size);
}
int main(void) {
    counter_t m;
    counter_frame slots[2];
    counter_ring ring = {.slots=slots, .capacity=2};
    counter_trace trace = {.write=sink, .user=&ring};
    assert(counter_init(&m));
    counter_start(&trace,&m,1000);
    counter_dispatch_traced(&m,COUNTER_EVENT_INCREMENT,&trace);
    counter_checkpoint(&trace,&m);
    counter_dispatch_traced(&m,COUNTER_EVENT_INCREMENT,&trace);
    counter_end(&trace);
    assert(ring.overwritten==3 && ring.count==2);
    assert(slots[ring.head].bytes[16]==3 && slots[1-ring.head].bytes[16]==4);
}
""")
    program = tmp_path / "main"
    subprocess.run([CC, *STRICT, "main.c", "counter.c", "-o", program], cwd=tmp_path, check=True)
    assert subprocess.check_output([program]) == RUN
    capture = tmp_path / "run.bin"
    capture.write_bytes(RUN)
    for cmd in ("decode", "compare"):
        result = CliRunner().invoke(app, [cmd, str(PATH), str(capture)])
        assert result.exit_code == 0, result.output


def test_gaps_and_divergence():
    """Check the first wrong result, recovery boundary and incomplete evidence."""

    def report(data):
        return compare(COUNTER, decode(COUNTER, data))

    assert report(RUN).status == "match"
    wrong = SECOND[:48] + words(1) + SECOND[56:]
    mismatch = report(HEADER + FIRST + CHECKPOINT + wrong + END)
    assert mismatch.status == "divergence"
    assert "Record 3 (increment)" in mismatch.details[0]
    assert "counter.smal:16" in mismatch.details[0]
    assert 'reference "accepted", device "refused"' in mismatch.details[0]
    assert report(HEADER + CHECKPOINT + wrong + END).status == "divergence"
    assert report(HEADER + FIRST + wrong + END).status == "incomplete"
    assert report(HEADER + CHECKPOINT + SECOND + END).status == "incomplete"
    assert report(RUN[:-24]).status == "incomplete"
    partial = HEADER[:40] + words(1) + HEADER[48:] + words(64, 2, 1, 1, 0, 0, 0, 2, 24, 4, 2)
    assert report(partial).status == "incomplete"
    assert "context" in report(partial).details[0]


@pytest.mark.parametrize(
    "bad",
    [
        RUN[:-1],
        RUN[:32] + words(2) + RUN[40:],
        RUN[:48] + words(0) + RUN[56:],
        RUN[:128] + words(999) + RUN[136:],
        HEADER + FIRST + words(40, 3, 2, 0, 99) + END,
    ],
)
def test_reject_invalid(bad):
    """Reject truncation, incompatible headers, bad IDs and invalid checkpoints."""
    with pytest.raises(ValueError):
        decode(COUNTER, bad)


def test_completion(tmp_path, monkeypatch):
    """Complete only valid names and keep saved filenames shell-readable."""
    import shlex

    from smal.cli.completion import candidates

    assert candidates(COUNTER, "sen") == ["send"]
    assert candidates(COUNTER, "send in") == ["send increment"]
    assert candidates(COUNTER, "send Re") == []
    assert candidates(COUNTER, "break Re") == ["break Ready"]
    assert candidates(COUNTER, "break re") == ["break reset"]
    assert candidates(COUNTER, "watch c") == ["watch count"]
    monkeypatch.chdir(tmp_path)
    folder = Path("saved runs")
    folder.mkdir()
    file = folder / "first run.jsonl"
    file.touch()
    (directory,) = candidates(COUNTER, "save sav")
    assert directory.endswith(os.sep)
    for prefix in (directory + "fi", 'save "saved runs/fi', "save 'saved runs/fi"):
        (match,) = candidates(COUNTER, prefix)
        assert shlex.split(match) == ["save", str(file)]
    assert candidates(COUNTER, "save missing/") == []


def test_rich_debug(monkeypatch):
    """Use styled, readable action calls while retaining plain piped output."""
    from smal.cli import display

    runner = CliRunner()
    args = ["debug", str(PATH)]
    plain = runner.invoke(app, args, input="send increment\nquit\n")
    assert "\x1b" not in plain.output and '[["display", 1]]' in plain.output
    monkeypatch.setattr(display, "interactive", lambda stream: True)
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    rich = runner.invoke(app, args, input="help\nsend increment\ncontext\nquit\n", color=True)
    assert rich.exit_code == 0, rich.output
    assert "\x1b[" in rich.output and "display(1)" in rich.output and "Guard #1" in rich.output
