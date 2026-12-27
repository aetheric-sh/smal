"""Check all reachable configurations with explicit resource limits."""

from pathlib import Path
from shlex import join

import typer

from smal.cli import traces
from smal.cli.arguments import Configurations, Dispatches, MachineFile, SaveCounterexample, Timeout
from smal.cli.commands.analyze import report
from smal.cli.display import message, progress, summary
from smal.cli.loading import load_machine
from smal.core.exploration import (
    DEFAULT_CONFIGURATIONS,
    DEFAULT_DISPATCHES,
    Status,
    check,
    estimate,
)


def run(
    path: MachineFile,
    max_configurations: Configurations = DEFAULT_CONFIGURATIONS,
    max_dispatches: Dispatches = DEFAULT_DISPATCHES,
    timeout: Timeout = None,
    save_counterexample: SaveCounterexample = None,
) -> None:
    """Check invariants, reachability and deadlocks by exhaustive exploration."""
    machine = load_machine(path)
    report(estimate(machine))
    with progress("Exploring reachable configurations"):
        result = check(
            machine,
            max_configurations=max_configurations,
            max_dispatches=max_dispatches,
            timeout=timeout,
        )
    summary(
        "Exploration",
        {
            "Reachable configurations": len(result.predecessors),
            "Dispatches": result.dispatches,
            **{f"  {event}": count for event, count in result.coverage.items()},
        },
    )
    outcome(path, result.status, result.reason, result.trace, machine.name, save_counterexample)


def outcome(
    path: Path,
    status: Status,
    reason: str,
    trace: tuple[str, ...] | None,
    machine: str,
    destination: Path | None,
) -> None:
    """Print the terminal result and an optional shortest reference replay."""
    style = {Status.PASS: "bold green", Status.FAIL: "bold red", Status.INCONCLUSIVE: "bold yellow"}
    message(f"{status}: {reason}" if reason else str(status), style[status])
    if destination is not None and trace is not None and status is Status.FAIL:
        failure = traces.Counterexample(
            format="smal-counterexample-v1", machine=machine, events=list(trace), reason=reason
        )
        traces.save(destination, path, failure.model_dump_json(indent=2) + "\n")
        message("Replay: " + join(["smal", "replay", str(path), str(destination)]), "cyan")
    elif trace:
        message("Replay: " + join(["smal", "simulate", str(path), *trace]), "cyan")
    elif trace == ():
        message("Failure in the initial configuration (no inputs)", "yellow")
    raise typer.Exit({Status.PASS: 0, Status.FAIL: 1, Status.INCONCLUSIVE: 3}[status])
