"""Validation reports across the CLI, structured model and verification stages."""

import json
import os
import shutil
import subprocess
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import pytest
from typer.testing import CliRunner

from smal.cli.app import app
from smal.core.diagnostics import ValidationPhase
from smal.core.exploration import Property, Status
from smal.report import build_report
from smal.verification import runner
from smal.verification.runner import TargetCheck

ROOT = Path(__file__).parents[1]
COUNTER = ROOT / "examples/counter/counter.smal"
INVALID = ROOT / "tests/fixtures/invalid"
EXPLORATION = ROOT / "tests/fixtures/exploration"
COMPILER = pytest.mark.skipif(
    not shutil.which(os.getenv("CC", "cc")), reason="C11 compiler unavailable"
)


@pytest.mark.parametrize(
    ("source", "options", "status", "marker"),
    [
        pytest.param(COUNTER, [], "PASS", "matched dispatches = 9", marks=COMPILER),
        pytest.param(
            COUNTER, ["--dispatch", "matrix"], "PASS", "matched dispatches = 9", marks=COMPILER
        ),
        pytest.param(COUNTER, ["--search-limit", "1"], "PASS", "SMAL2203", marks=COMPILER),
        (INVALID / "duplicate.smal", [], "FAIL", "SMAL1002"),
        (INVALID / "structure.smal", [], "FAIL", "SMAL1201"),
        (INVALID / "overlap.smal", [], "FAIL", "SMAL2105"),
        (INVALID / "overlap.smal", ["--search-limit", "1"], "INCONCLUSIVE", "SMAL2106"),
        (EXPLORATION / "invariant.smal", [], "FAIL", "payment_required"),
        (COUNTER, ["--max-dispatches", "1"], "INCONCLUSIVE", "Dispatch limit reached"),
        (COUNTER, ["--max-configurations", "1"], "INCONCLUSIVE", "Configuration limit reached"),
    ],
)
def test_report_destinations(tmp_path, source, options, status, marker):
    """Compare file and stdout bytes and reconcile both projections with the checks."""
    cli = CliRunner()
    code = {"PASS": 0, "FAIL": 1, "INCONCLUSIVE": 3}[status]
    reports = {}
    for fmt in ("text", "json"):
        args = ["report", str(source), "--format", fmt, *options]
        result = cli.invoke(app, args)
        assert result.exit_code == code, (result.output, result.exception)
        assert result.stderr == "" and "\x1b" not in result.stdout
        target = tmp_path / "results" / f"report.{fmt}"
        saved = cli.invoke(app, [*args, "--output", str(target)])
        assert saved.exit_code == code and saved.output == ""
        assert target.read_bytes() == result.stdout.encode()
        reports[fmt] = result.stdout
    text = reports["text"]
    data = json.loads(reports["json"])
    assert marker in text
    assert data["status"] == status and f"Overall  {status}" in text
    assert data["smal_version"] == version("smal-lang")
    assert data["input_file"] == str(source)
    assert data["command"][:3] == ["smal", "report", str(source)]
    strategy = "matrix" if "matrix" in options else "table"
    assert data["dispatch"] == strategy
    assert f"--dispatch {strategy}" in text
    counts = Counter(item["status"] for item in data["checks"])
    for key in ("PASS", "FAIL", "SKIPPED", "INCONCLUSIVE"):
        assert data["summary"][key] == counts[key]
    for item in data["checks"]:
        assert item["detail"] and item["name"] in text
        assert item["detail"] in text


@COMPILER
def test_report_evidence():
    """Keep warnings on successful checks and expose bounds, coverage and build commands."""
    report = build_report(COUNTER, search_limit=1, timeout=30)
    checks = {c.name: c for c in report.checks}
    ranges = checks[ValidationPhase.RANGES]
    assert ranges.status == Status.PASS
    assert report.summary["warnings"] == len(ranges.diagnostics) > 0
    assert report.summary["errors"] == 0
    assert all(d.code == "SMAL2203" for d in ranges.diagnostics)
    assert report.limits["timeout"] == 30
    assert checks["Configuration and dispatch bounds"].metrics["product_configurations"] == 9
    assert checks["Reachable input coverage"].metrics["by_event"] == dict.fromkeys(
        ["increment", "decrement", "reset"], 3
    )
    assert "-fsanitize=address,undefined" in checks[TargetCheck.SANITIZE].command
    for phase in (TargetCheck.COMPARE, TargetCheck.COMPARE_SANITIZED):
        assert checks[phase].metrics["matched_dispatches"] == 9


def test_source_and_replay(tmp_path):
    """Retain related locations, quoted replay arguments and initial failures."""
    overlap = build_report(INVALID / "overlap.smal")
    diagnostic = next(c for c in overlap.checks if c.status == Status.FAIL).diagnostics[0]
    assert diagnostic.span.start.line == 12 and diagnostic.related[0].start.line == 10
    path = tmp_path / "test path.smal"
    source = (EXPLORATION / "invariant.smal").read_text()
    path.write_text(source)
    report = build_report(path)
    assert report.trace == ("deliver",)
    assert report.replay == f"smal simulate '{path}' deliver"
    failed = next(c for c in report.checks if c.name == Property.INVARIANTS)
    assert failed.location.start.line == 9
    assert report.summary["errors"] == 1
    path.write_text(source.replace("not sent or paid", "false"))
    result = CliRunner().invoke(app, ["report", str(path)])
    assert result.exit_code == 1 and "no inputs" in result.stdout


def test_report_io(tmp_path):
    """Protect the input and report I/O errors independently of validation."""
    path = tmp_path / "bad.smal"
    path.write_text("events: [")
    cli = CliRunner()
    for output in (path, tmp_path):
        result = cli.invoke(app, ["report", str(path), "-o", str(output)])
        assert result.exit_code == 2 and not result.stdout and result.stderr
    assert path.read_text() == "events: ["
    result = cli.invoke(app, ["report", str(tmp_path / "missing.smal")])
    assert result.exit_code == 2 and "missing.smal" in result.stderr
    result = cli.invoke(app, ["report", str(path), "--format", "json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["checks"][0]["diagnostics"][0]["code"] == "SMAL1001"


def test_compiler_unavailable(monkeypatch):
    """A missing build prerequisite must leave downstream checks skipped."""
    monkeypatch.setenv("CC", "missing-compiler")
    report = build_report(EXPLORATION / "counter.smal")
    checks = {c.name: c for c in report.checks}
    assert report.status == Status.INCONCLUSIVE
    assert checks[Property.INVARIANTS].status == Status.PASS
    assert checks[TargetCheck.BUILD].status == Status.INCONCLUSIVE
    assert checks[TargetCheck.SANITIZE].status == "SKIPPED"
    assert checks[TargetCheck.COMPARE].status == "SKIPPED"


def test_target_diagnostic(tmp_path):
    """Expose unsupported ranges at their source declaration."""
    path = tmp_path / "wide.smal"
    path.write_text("""machine: Wide
initial: Ready
events: [tick]
context:
  x: {type: int, min: 0, max: 18446744073709551616, initial: 0}
states:
  Ready:
    transitions: [{on: tick}]
""")
    report = build_report(path)
    failure = next(c for c in report.checks if c.status == Status.FAIL)
    assert failure.name == TargetCheck.GENERATE
    assert failure.diagnostics[0].code == "SMAL3001"
    assert report.summary["errors"] == 1


@COMPILER
def test_rollback_report(tmp_path):
    """Limit rollback evidence to the one failing input without claiming equivalence."""
    path = tmp_path / "risk.smal"
    path.write_text("""machine: Risk
initial: Ready
events: [tick]
context:
  n: {type: uint8, max: 1, initial: 0}
states:
  Ready:
    transitions: [{on: tick, update: {n: n + 1}}]
""")
    result = build_report(path, search_limit=1)
    assert result.status == Status.FAIL
    assert result.trace == ("tick", "tick")
    for check in result.checks[-2:]:
        assert "rollback" in check.detail and check.metrics["matched_dispatches"] == 1


def test_partial_comparison(monkeypatch, tmp_path):
    """Stop on a sanitizer mismatch and retain partial strict comparison coverage."""

    def execute(command, deadline, data=""):
        if not data:
            return subprocess.CompletedProcess(command, 0, "", "")
        output = (
            "Ready\nReady accepted none 0\n"
            if command[0].name == "strict"
            else "Ready\nReady refused none 0\n"
        )
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr(runner, "_run", execute)
    monkeypatch.setattr(runner, "BATCH_SIZE", 1)
    machine = tmp_path / "tiny.smal"
    machine.write_text("""machine: Tiny
initial: Ready
events: [tick, unused]
states:
  Ready:
    transitions: [{on: tick}]
""")
    result = build_report(machine)
    assert result.status == Status.FAIL and result.trace == ("tick",)
    strict, sanitized = result.checks[-2:]
    assert strict.status == Status.INCONCLUSIVE
    assert strict.metrics["matched_dispatches"] == 1
    assert sanitized.status == Status.FAIL and "ASan/UBSan" in sanitized.detail
