"""Structured evidence from a single validation and verification run."""

from importlib.metadata import version
from pathlib import Path
from shlex import join
from typing import Literal

from pydantic import BaseModel, Field, computed_field

from smal.codegen.c import CBackend, COptions, DispatchStrategy
from smal.core.diagnostics import (
    Diagnostic,
    Severity,
    SourceSpan,
    ValidationPhase,
    ValidationProgress,
)
from smal.core.exploration import DEFAULT_CONFIGURATIONS, DEFAULT_DISPATCHES, Property, Status
from smal.core.ir import MachineIR
from smal.core.semantics.lowering import DEFAULT_SEARCH_LIMIT
from smal.core.validation import analyze_file
from smal.verification import Verification, verify
from smal.verification.runner import TargetCheck, VerificationProgress


class Finding(BaseModel):
    """One executed or skipped check, with its evidence."""

    stage: str
    name: str
    status: Status | Literal["SKIPPED"]
    detail: str
    diagnostics: tuple[Diagnostic, ...] = ()
    location: SourceSpan | None = None
    command: list[str] | None = None
    metrics: dict[str, int | dict[str, int]] = Field(default_factory=dict)


class Report(BaseModel):
    """Machine-readable report shared by the CLI renderers."""

    input_file: str
    smal_version: str
    dispatch: DispatchStrategy
    command: list[str]
    limits: dict[str, int | None]
    status: Status
    checks: list[Finding]
    trace: tuple[str, ...] | None = None
    replay: str | None = None

    @computed_field
    @property
    def summary(self) -> dict[str, int]:
        """Count findings separately from check outcomes."""
        counts = dict.fromkeys([s.value for s in Status] + ["SKIPPED", "errors", "warnings"], 0)
        for check in self.checks:
            counts[check.status] += 1
            errors = sum(d.severity == Severity.ERROR for d in check.diagnostics)
            counts["errors"] += errors or int(check.status == Status.FAIL)
            counts["warnings"] += sum(d.severity == Severity.WARNING for d in check.diagnostics)
        return counts


def _validation(
    machine: MachineIR | None,
    progress: ValidationProgress,
    diagnostics: list[Diagnostic],
    status: Status,
) -> list[Finding]:
    details = {
        ValidationPhase.YAML: "Read one YAML document.",
        ValidationPhase.STRUCTURE: "Parsed the schema and expressions.",
        ValidationPhase.DECLARATIONS: "Resolved names and checked types.",
        ValidationPhase.GRAPH: "Verified targets and structural reachability.",
        ValidationPhase.INVARIANTS: "Checked predicate types.",
        ValidationPhase.TRANSITIONS: "Checked updates, action signatures and guard overlap.",
        ValidationPhase.RANGES: "All integer assignments and arguments proved safe.",
    }
    metrics = {
        ValidationPhase.INVARIANTS: {"predicates": progress.predicates},
        ValidationPhase.TRANSITIONS: {"guard_pairs": progress.guard_pairs},
        ValidationPhase.RANGES: {"range_checks": progress.range_checks},
    }
    if machine:
        details[ValidationPhase.STRUCTURE] = f"Parsed machine {machine.name}."
        metrics[ValidationPhase.DECLARATIONS] = {
            "variables": len(machine.context),
            "constants": len(machine.constants),
            "actions": len(machine.actions),
        }
        metrics[ValidationPhase.GRAPH] = {
            "states": len(machine.states),
            "final_states": len(machine.final),
        }
        metrics[ValidationPhase.TRANSITIONS]["transitions"] = len(machine.transitions)
    checks = []
    blocked = False
    for item in ValidationPhase:
        finding = Finding(stage="Validation", name=item, status=Status.PASS, detail=details[item])
        if blocked:
            finding.status = "SKIPPED"
            finding.detail = f"Validation stopped at {progress.phase}."
        else:
            finding.metrics = metrics.get(item, {})
            if item == progress.phase and diagnostics:
                finding.status = status
                finding.detail = "Runtime checks required." if machine else "See diagnostics below."
                finding.diagnostics = tuple(diagnostics)
                blocked = machine is None
            elif item == ValidationPhase.RANGES and not progress.range_checks:
                finding.status, finding.detail = "SKIPPED", "No integer updates or arguments."
            elif item == ValidationPhase.INVARIANTS and not progress.predicates:
                finding.status, finding.detail = "SKIPPED", "No invariants declared."
        checks.append(finding)
    return checks


def _reference(machine: MachineIR, result: Verification) -> list[Finding]:
    ref = result.reference
    bound = ref.estimate
    checks = [
        Finding(
            stage="State space",
            name="Configuration and dispatch bounds",
            status=Status.PASS,
            detail="Upper bounds before exploration.",
            metrics={
                "states": bound.states,
                "domains": dict(bound.domains),
                "events": bound.events,
                "configurations": bound.configurations,
                "dispatches": bound.dispatches,
                "product_configurations": bound.configurations**2,
            },
        ),
    ]
    complete = ref.status == Status.PASS or ref.violation == Property.REACHABILITY
    coverage = {
        "configurations": len(ref.predecessors),
        "dispatches": ref.dispatches,
        "by_event": dict(ref.coverage),
    }
    checks.append(
        Finding(
            stage="Reference",
            name="Reachable input coverage",
            status=Status.PASS if complete else Status.INCONCLUSIVE,
            detail="All reachable inputs explored." if complete else ref.reason,
            metrics=coverage,
        )
    )
    for prop in Property:
        finding = Finding(
            stage="Reference", name=prop, status=Status.PASS, detail="No violation found."
        )
        if prop == Property.INVARIANTS and not machine.invariants:
            finding.status, finding.detail = "SKIPPED", "No invariants declared."
        elif prop == ref.violation:
            finding.status, finding.detail = Status.FAIL, ref.reason
            finding.location = ref.location
        elif not complete:
            finding.status = Status.INCONCLUSIVE if ref.dispatches else "SKIPPED"
            finding.detail = "Exploration stopped before this property could be established."
        elif prop == Property.INVARIANTS:
            finding.detail = "Satisfied " + ", ".join(name for name, _ in machine.invariants)
        checks.append(finding)
    return checks


def _targets(progress: VerificationProgress, blocked: str, rollback: bool) -> list[Finding]:
    checks = []
    for phase in TargetCheck:
        check = Finding(
            stage="Generated C",
            name=phase,
            status="SKIPPED",
            detail=blocked,
            command=progress.commands.get(phase),
        )
        if phase in progress.compared:
            check.metrics["matched_dispatches"] = progress.compared[phase]
        if phase in progress.passed:
            check.status = Status.PASS
            if phase in progress.compared:
                check.detail = (
                    "Confirmed range error and rollback on the failing input only."
                    if rollback
                    else "Matched initial state, results, snapshots, errors and ordered effects."
                )
            else:
                check.detail = {
                    TargetCheck.GENERATE: "Rendered the header and implementation.",
                    TargetCheck.DETERMINISM: "Two independent generations matched.",
                    TargetCheck.BUILD: "Compiled with strict warnings.",
                    TargetCheck.SANITIZE: "Built a standalone instrumented probe.",
                }[phase]
        elif phase == progress.active:
            check.status = progress.failure
            check.detail = progress.reason
            if progress.diagnostic:
                check.detail = "The machine cannot be represented by the C backend."
                check.diagnostics = (progress.diagnostic,)
        elif phase in progress.compared:
            check.status = Status.INCONCLUSIVE
            check.detail = f"Comparison interrupted by {progress.active}."
        checks.append(check)
    return checks


def build_report(
    path: Path,
    *,
    dispatch: DispatchStrategy | str = DispatchStrategy.SWITCH,
    search_limit: int = DEFAULT_SEARCH_LIMIT,
    max_configurations: int = DEFAULT_CONFIGURATIONS,
    max_dispatches: int = DEFAULT_DISPATCHES,
    timeout: int | None = None,
) -> Report:
    """Validate once, preserving all completed checks if any prerequisite fails."""
    options = COptions(dispatch=dispatch)
    validation = ValidationProgress()
    machine, diagnostics = analyze_file(path, search_limit=search_limit, progress=validation)
    status = Status.PASS
    if machine is None:
        status = Status.INCONCLUSIVE if diagnostics[-1].code == "SMAL2106" else Status.FAIL
    checks = _validation(machine, validation, diagnostics, status)
    limits = dict(
        max_configurations=max_configurations, max_dispatches=max_dispatches, timeout=timeout
    )
    command = [
        "smal",
        "report",
        str(path),
        "--dispatch",
        str(options.dispatch),
        "--search-limit",
        str(search_limit),
    ]
    for option, value in limits.items():
        if value is not None:
            command.extend(["--" + option.replace("_", "-"), str(value)])
    progress = VerificationProgress()
    trace = None
    rollback = False
    if machine is None:
        blocked = f"Validation stopped at {validation.phase}."
        checks.append(
            Finding(
                stage="State space",
                name="Configuration and dispatch bounds",
                status="SKIPPED",
                detail=blocked,
            )
        )
        for name in ("Reachable input coverage", *Property):
            checks.append(Finding(stage="Reference", name=name, status="SKIPPED", detail=blocked))
    else:
        result = verify(machine, backend=CBackend(options), progress=progress, **limits)
        status, trace = result.status, result.trace
        checks.extend(_reference(machine, result))
        rollback = result.reference.range_error is not None
        blocked = (
            f"Stopped at {progress.active}."
            if progress.active
            else "Requires completed reference checks."
        )
    checks.extend(_targets(progress, blocked, rollback))
    return Report(
        input_file=str(path),
        smal_version=version("smal-lang"),
        dispatch=options.dispatch,
        command=command,
        limits={"search_limit": search_limit, **limits},
        status=status,
        checks=checks,
        trace=trace,
        replay=join(["smal", "simulate", str(path), *trace]) if trace else None,
    )
