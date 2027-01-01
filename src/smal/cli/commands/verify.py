"""Verify generated C against the reference interpreter."""

from smal.cli.arguments import (
    Configurations,
    Dispatch,
    Dispatches,
    MachineFile,
    SaveCounterexample,
    Timeout,
)
from smal.cli.commands.analyze import report
from smal.cli.commands.check import outcome
from smal.cli.display import message, progress, summary
from smal.cli.loading import load_machine
from smal.codegen.c import CBackend, COptions, DispatchStrategy
from smal.core.exploration import DEFAULT_CONFIGURATIONS, DEFAULT_DISPATCHES, Status, estimate
from smal.debug.format import Level
from smal.verification import verify


def run(
    path: MachineFile,
    max_configurations: Configurations = DEFAULT_CONFIGURATIONS,
    max_dispatches: Dispatches = DEFAULT_DISPATCHES,
    timeout: Timeout = None,
    trace: Level = Level.OFF,
    dispatch: Dispatch = DispatchStrategy.TABLE,
    save_counterexample: SaveCounterexample = None,
) -> None:
    """Compare generated C11 and sanitized C with the reference interpreter."""
    machine = load_machine(path)
    report(estimate(machine), product=True)
    with progress("Checking reference behavior and verifying generated C"):
        result = verify(
            machine,
            backend=CBackend(COptions(dispatch=dispatch, trace=trace)),
            max_configurations=max_configurations,
            max_dispatches=max_dispatches,
            timeout=timeout,
        )
    summary(
        "Verification",
        {
            "Reachable configurations": len(result.reference.predecessors),
            "Reference dispatches": result.reference.dispatches,
        },
    )
    if result.status is Status.PASS:
        message("Deterministic C generation, C11 and ASan/UBSan comparisons complete", "green")
    outcome(path, result.status, result.reason, result.trace, machine.name, save_counterexample)
