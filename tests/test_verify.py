"""Exercise the complete verification pipeline, including deliberately faulty targets."""

import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from smal import Machine
from smal.codegen.c import CBackend, COptions, DispatchStrategy
from smal.core.exploration import Status
from smal.core.interpreter import RangeError, simulate
from smal.core.semantics import lower
from smal.verification import runner, verify

ROOT = Path(__file__).parents[1]
COMMAND = Path(sys.executable).with_name("smal.exe" if sys.platform == "win32" else "smal")
COMPILER = pytest.mark.skipif(
    not shutil.which(os.getenv("CC", "cc")), reason="C11 compiler unavailable"
)


def _example(name):
    return lower(Machine.from_file(ROOT / "examples" / name / f"{name}.smal"))


def _cli(*args):
    return subprocess.run([COMMAND, "verify", *args], cwd=ROOT, text=True, capture_output=True)


@COMPILER
@pytest.mark.parametrize(
    ("name", "count"), [("counter", 9), ("traffic_light", 10), ("turnstile", 4), ("review", 6)]
)
@pytest.mark.parametrize("strategy", DispatchStrategy)
def test_examples(name, count, strategy):
    """Verify every reachable dispatch, including refusals and final states."""
    run = _cli(f"examples/{name}/{name}.smal", "--timeout", "30", "--dispatch", strategy)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "Product configuration bound:" in run.stdout
    assert f"Reference dispatches: {count}" in run.stdout
    assert "ASan/UBSan" in run.stdout
    assert run.stdout.endswith("PASS\n")


def test_limits():
    """A truncated traversal must never be reported as successful verification."""
    path = "examples/counter/counter.smal"
    for limit in ("--max-configurations", "--max-dispatches"):
        run = _cli(path, limit, "1")
        assert run.returncode == 3
        assert "INCONCLUSIVE" in run.stdout and "PASS" not in run.stdout
    assert _cli(path, "--timeout", "0").returncode == 2
    run = _cli("tests/fixtures/exploration/deadlock.smal")
    assert run.returncode == 1
    assert "Replay: smal simulate tests/fixtures/exploration/deadlock.smal shortcut" in run.stdout


def _fault(*changes, strategy="switch"):
    class Fault(CBackend):
        def generate(self, machine):
            header, source = super().generate(machine)
            text = source.content
            for old, new in changes:
                assert old in text
                text = text.replace(old, new, 1)
            return header, replace(source, content=text)

    return Fault(COptions(dispatch=strategy))


@COMPILER
@pytest.mark.parametrize(
    ("name", "changes", "trace"),
    [
        ("counter", [(".count = UINT8_C(0)", ".count = UINT8_C(1)")], ()),
        ("counter", [(".count < ", ".count <= ")], ("increment",) * 3),
        ("counter", [(".count + ", ".count - ")], ("increment",)),
        (
            "review",
            [("next.state = REVIEW_STATE_APPROVED", "next.state = REVIEW_STATE_REJECTED")],
            ("approve",),
        ),
        ("counter", [("COUNTER_REFUSED", "COUNTER_ACCEPTED")], ("decrement",)),
        (
            "turnstile",
            [
                ("ACTION_UNLOCK", "ACTION_TEMP"),
                ("ACTION_BEEP", "ACTION_UNLOCK"),
                ("ACTION_TEMP", "ACTION_BEEP"),
            ],
            ("coin",),
        ),
        (
            "counter",
            [("(next.context).count", "machine->context.count")],
            ("increment", "decrement"),
        ),
        (
            "counter",
            [
                (
                    ".result = COUNTER_REFUSED",
                    ".result = COUNTER_REFUSED, .error = COUNTER_ERROR_RANGE",
                )
            ],
            ("decrement",),
        ),
    ],
)
def test_seeded_defects(name, changes, trace):
    """Every fault yields a shortest trace replayable in the interpreter."""
    machine = _example(name)
    result = verify(machine, backend=_fault(*changes))
    assert result.status is Status.FAIL
    assert result.trace == trace, result.reason
    assert "expected" in result.reason and "got" in result.reason
    assert len(list(simulate(machine, result.trace))) == len(trace)


@COMPILER
def test_sanitizer_failure():
    """Catch signed overflow even when normal dispatch observations match."""
    backend = _fault(
        (
            "case COUNTER_EVENT_INCREMENT:",
            """case COUNTER_EVENT_INCREMENT:
        { volatile int32_t x = INT32_MAX; x += 1; }""",
        )
    )
    result = verify(_example("counter"), backend=backend)
    assert result.status is Status.FAIL
    assert "ASan/UBSan" in result.reason and "overflow" in result.reason
    assert result.trace == ("increment",)


@COMPILER
def test_range_error(monkeypatch):
    """A matching rollback is still a property failure. A wrong error is observable."""
    machine = lower(
        Machine.from_yaml("""
machine: Risk
initial: Ready
events: [tick]
context:
  n: {type: uint8, max: 1, initial: 0}
states:
  Ready:
    transitions:
      - {on: tick, update: {n: n + 1}}
"""),
        search_limit=1,
    )
    result = verify(machine, backend=CBackend(COptions(dispatch="table")))
    assert result.status is Status.FAIL
    assert result.trace == ("tick", "tick")
    assert result.reason == result.reference.reason
    with pytest.raises(RangeError):
        list(simulate(machine, result.trace))
    defect = verify(machine, backend=_fault(("RISK_ERROR_RANGE", "RISK_ERROR_UNKNOWN_EVENT")))
    assert defect.trace == result.trace
    assert "error range" in defect.reason and "error unknown_event" in defect.reason
    monkeypatch.setenv("CC", "missing-compiler")
    assert verify(machine).status is Status.FAIL


@COMPILER
@pytest.mark.parametrize("strategy", DispatchStrategy)
@settings(max_examples=12, deadline=None, derandomize=True)
@given(limit=st.integers(1, 8), start=st.integers(-8, 0), step=st.integers(1, 4))
def test_generated_machines(strategy, limit, start, step):
    """Exercise generated bounded machines through both compiled targets in CI."""
    machine = lower(
        Machine.from_yaml(f"""
machine: Generated
initial: Ready
events: [advance, reset]
context:
  n: {{type: int16, min: -8, max: {limit}, initial: {start}}}
  flag: {{type: bool, initial: false}}
actions:
  report:
    params:
      - {{name: value, type: int16}}
      - {{name: flag_value, type: bool}}
states:
  Ready:
    transitions:
      - on: advance
        guard: n + {step} <= {limit}
        update: {{n: n + {step}, flag: not flag}}
        actions: [{{call: report, args: [n, flag]}}]
      - on: reset
        update: {{n: {start}, flag: false}}
""")
    )
    result = verify(machine, backend=CBackend(COptions(prefix="unit", dispatch=strategy)))
    assert result.status is Status.PASS, result.reason
    assert result.reference.dispatches == 2 * ((limit - start) // step + 1)


@COMPILER
def test_domain_extremes():
    """Restore full-width signed, unsigned and nominal values in action arguments."""
    machine = lower(
        Machine.from_yaml("""
machine: Limits
initial: Start
events: [show]
context:
  low: {type: int64, initial: -9223372036854775808}
  high: {type: uint64, initial: 18446744073709551615}
  mode: {type: enum, values: [zulu, alpha], initial: alpha}
actions:
  show_values:
    params:
      - {name: z, type: uint64}
      - {name: a, type: int64}
      - {name: m, type: enum, ref: mode}
states:
  Start:
    transitions:
      - on: show
        actions: [{call: show_values, args: [high, low, mode]}]
""")
    )
    result = verify(machine)
    assert result.status is Status.PASS, result.reason


@COMPILER
def test_batches():
    """Check a shortest counterexample past the first 4096 dispatches."""
    machine = lower(
        Machine.from_yaml("""
machine: Long
initial: Ready
events: [advance, reset]
context:
  n: {type: uint16, max: 2050, initial: 0}
states:
  Ready:
    transitions:
      - {on: advance, guard: n < 2050, update: {n: n + 1}}
      - {on: reset, update: {n: 0}}
""")
    )
    backend = _fault((".n < ", ".n <= "))
    result = verify(machine, backend=backend)
    assert result.status is Status.FAIL
    assert result.trace == ("advance",) * 2051, result.reason


def test_unavailable_compiler(monkeypatch):
    """A missing toolchain is not evidence of equivalence."""
    monkeypatch.setenv("CC", "missing-compiler")
    run = _cli("examples/review/review.smal")
    assert run.returncode == 3
    assert "missing-compiler" in run.stdout and "INCONCLUSIVE" in run.stdout


def test_nondeterminism():
    """Compare both rendered artifacts before running any compiler."""

    class Unstable(CBackend):
        def generate(self, machine):
            header, source = super().generate(machine)
            return replace(header, content=header.content + next(suffixes)), source

    suffixes = iter(["", " "])
    result = verify(_example("counter"), backend=Unstable())
    assert result.status is Status.FAIL
    assert "deterministic" in result.reason


def test_unrepresentable():
    """Preserve source diagnostics for unsupported C ranges."""
    machine = lower(
        Machine.from_yaml("""
machine: Wide
initial: Ready
events: [tick]
context:
  x: {type: int, min: 0, max: 18446744073709551616, initial: 0}
states:
  Ready:
    transitions: [{on: tick}]
""")
    )
    result = verify(machine)
    assert result.status is Status.FAIL and "SMAL3001" in result.reason


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        ("compile", Status.FAIL),
        ("sanitizers", Status.INCONCLUSIVE),
        ("memory", Status.INCONCLUSIVE),
        ("timeout", Status.INCONCLUSIVE),
        ("extra", Status.FAIL),
        ("truncated", Status.FAIL),
    ],
)
def test_incomplete_runs(monkeypatch, failure, expected):
    """Compilation failures, broken probes and resource limits can never pass."""

    def run(command, deadline, data=""):
        if failure == "memory":
            raise MemoryError
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 1)
        if not data:
            code = int(
                failure == "compile"
                or (failure == "sanitizers" and "-fsanitize=address,undefined" in command)
            )
            return subprocess.CompletedProcess(command, code, "", "tool error")
        output = "Ready\nReady accepted none 0\nextra\n" if failure == "extra" else ""
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr(runner, "_run", run)
    machine = lower(
        Machine.from_yaml("""
machine: Tiny
initial: Ready
events: [tick]
states:
  Ready:
    transitions: [{on: tick}]
""")
    )
    result = verify(machine)
    assert result.status is expected


def test_build_deadline(monkeypatch):
    """Time spent after reference exploration still consumes the same budget."""
    ticks = iter([0, 2])
    monkeypatch.setattr(runner, "monotonic", lambda: next(ticks))
    assert verify(_example("counter"), timeout=1).status is Status.INCONCLUSIVE


@COMPILER
def test_table_target_defect():
    """Detect a wrong destination in one explicit record."""
    backend = _fault(
        (
            ".target = REVIEW_STATE_APPROVED",
            ".target = REVIEW_STATE_REJECTED",
        ),
        strategy="table",
    )
    result = verify(_example("review"), backend=backend)
    assert result.status is Status.FAIL
    assert result.trace == ("approve",)


@COMPILER
@pytest.mark.parametrize("strategy", DispatchStrategy)
@pytest.mark.parametrize("level", ["off", "full"])
def test_late_failure(strategy, level):
    """Discard staged context and prior effects when a later argument exceeds its range."""
    machine = lower(
        Machine.from_yaml("""
machine: Payment
initial: Open
final: [Closed]
events: [pay]
context:
  x: {type: uint8, max: 2, initial: 0}
actions:
  beep: {}
  record:
    params: [{name: amount, type: uint8, max: 1}]
states:
  Open:
    transitions:
      - on: pay
        target: Closed
        update: {x: 2 - x}
        actions: [{call: beep}, {call: record, args: [x]}]
  Closed: {transitions: []}
"""),
        search_limit=1,
    )
    seen = []
    with pytest.raises(RangeError) as caught:
        list(simulate(machine, ["pay"], observer=seen.append))
    assert seen[0].error is caught.value and seen[0].step is None and not seen[0].changes
    assert caught.value.span == machine.transitions[0].actions[1].args[0].span
    result = verify(machine, backend=CBackend(COptions(dispatch=strategy, trace=level)))
    assert result.status is Status.FAIL
    assert result.trace == ("pay",)
    assert result.reference.range_error
    assert result.reason == result.reference.reason
