"""Run an event sequence and print the observable trace as JSON Lines."""

import json
from typing import Annotated

import typer

from smal.cli import display
from smal.cli.arguments import MachineFile
from smal.cli.loading import load_machine
from smal.core.interpreter import RangeError, simulate


def run(
    path: MachineFile,
    events: Annotated[list[str], typer.Argument(metavar="EVENT", help="Events in input order")],
) -> None:
    """Run events from the initial state and print one JSON record per event."""
    machine = load_machine(path)
    for event in events:
        if event not in machine.events:
            display.error(f"Unknown event {event!r}. Expected one of {', '.join(machine.events)}")
            raise typer.Exit(2)
    try:
        for step in simulate(machine, events):
            print(
                json.dumps(
                    {
                        "input": step.event,
                        "result": step.result,
                        "state": step.configuration.state,
                        "context": dict(step.configuration.context),
                        "effects": [[effect.name, *effect.args] for effect in step.effects],
                    }
                )
            )
    except RangeError as error:
        display.error(str(error))
        raise typer.Exit(1) from error
