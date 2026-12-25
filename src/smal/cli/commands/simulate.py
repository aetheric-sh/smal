"""Run an event sequence and print the observable trace as JSON Lines."""

import json
import sys
from argparse import Namespace
from pathlib import Path

from smal.cli.loading import load_machine
from smal.core.interpreter import RangeError, simulate


def register(commands) -> None:
    """Register the simulate subcommand."""
    description = "Run events from the initial state and print one JSON record per event"
    parser = commands.add_parser("simulate", help=description, description=description)
    parser.add_argument("path", type=Path, metavar="FILE", help="SMAL machine file")
    parser.add_argument("events", nargs="+", metavar="EVENT", help="event names in input order")
    parser.set_defaults(handler=run)


def run(args: Namespace) -> int:
    """Validate the complete input sequence before emitting a trace."""
    machine = load_machine(args.path)
    for event in args.events:
        if event not in machine.events:
            print(
                f"Unknown event {event!r}. Expected one of {', '.join(machine.events)}",
                file=sys.stderr,
            )
            return 2
    try:
        for step in simulate(machine, args.events):
            print(
                json.dumps(
                    {
                        "input": step.event,
                        "verdict": step.verdict,
                        "state": step.configuration.state,
                        "context": dict(step.configuration.context),
                        "effects": [[effect.name, *effect.args] for effect in step.effects],
                    }
                )
            )
    except RangeError as error:
        print(error, file=sys.stderr)
        return 1
    return 0
