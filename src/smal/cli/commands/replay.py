"""Replay saved inputs against the reference interpreter."""

import json
from pathlib import Path
from typing import Annotated

import typer

from smal.cli import display, traces
from smal.cli.arguments import MachineFile
from smal.cli.loading import load_machine
from smal.core.interpreter import (
    Configuration,
    RangeError,
    Result,
    dispatch,
    initial_configuration,
    simulate,
    violated_invariant,
)
from smal.core.ir import MachineIR


def _check_endpoint(machine: MachineIR, current: Configuration) -> None:
    """Check the reached configuration, including a zero-input failure."""
    failed = violated_invariant(machine, current)
    if failed is not None:
        display.error(f"Invariant {failed!r} failed in {current.state}")
        raise typer.Exit(1)
    if current.state not in machine.final and not any(
        dispatch(machine, current, event).result is Result.ACCEPTED for event in machine.events
    ):
        display.error(f"Deadlock in {current.state}")
        raise typer.Exit(1)
    display.message("Reference path completed. Run smal verify to check generated C.", stderr=True)


def run(
    path: MachineFile,
    trace: Annotated[
        Path, typer.Argument(metavar="TRACE", help="JSON Lines, YAML trace or counterexample JSON")
    ],
) -> None:
    """Replay a saved run and stop at the first changed observation or failure."""
    machine = load_machine(path)
    saved = traces.read(trace)
    if isinstance(saved, traces.Counterexample):
        if saved.machine != machine.name:
            display.error(f"Counterexample for {saved.machine!r}, expected {machine.name!r}")
            raise typer.Exit(2)
        events = saved.events
        display.message(f"Recorded failure: {saved.reason}", stderr=True)
    else:
        events = [row.input for row in saved]
    traces.validate_events(machine, events)
    current = initial_configuration(machine)
    try:
        for number, step in enumerate(simulate(machine, events), 1):
            current = step.configuration
            actual = traces.record(step)
            print(json.dumps(actual))
            if isinstance(saved, list):
                for field, expected in saved[number - 1].model_dump().items():
                    # JSON distinguishes true from 1, unlike Python equality.
                    before = json.dumps(expected, sort_keys=True)
                    after = json.dumps(actual[field], sort_keys=True)
                    if before != after:
                        display.error(
                            f"Step {number} ({step.event}), {field}: expected {before}, got {after}"
                        )
                        raise typer.Exit(1)
        if isinstance(saved, traces.Counterexample):
            _check_endpoint(machine, current)
    except RangeError as error:
        display.error(str(error))
        raise typer.Exit(1) from error
