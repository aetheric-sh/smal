"""Run an event sequence and print the observable trace as JSON Lines."""

import json
from pathlib import Path
from typing import Annotated

import typer

from smal.cli import display, traces
from smal.cli.arguments import MachineFile
from smal.cli.loading import load_machine
from smal.core.interpreter import RangeError, simulate


def run(
    path: MachineFile,
    events: Annotated[list[str], typer.Argument(metavar="EVENT", help="Events in input order")],
    save_trace: Annotated[
        Path | None,
        typer.Option("--save-trace", "-o", help="Also save completed runs as JSON Lines."),
    ] = None,
) -> None:
    """Run events from the initial state and print one JSON record per event."""
    machine = load_machine(path)
    traces.validate_events(machine, events)
    lines = []
    try:
        for step in simulate(machine, events):
            line = json.dumps(traces.record(step))
            print(line)
            if save_trace is not None:
                lines.append(line)
    except RangeError as error:
        display.error(str(error))
        raise typer.Exit(1) from error
    if save_trace is not None:
        traces.save(save_trace, path, "\n".join(lines) + "\n")
