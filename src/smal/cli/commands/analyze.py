"""Report reference state-space bounds."""

from argparse import Namespace
from pathlib import Path

from smal.cli.loading import load_machine
from smal.core.exploration import Estimate, estimate


def register(commands) -> None:
    """Register the analyze command."""
    description = "Estimate the reference state space without exploration"
    parser = commands.add_parser("analyze", help=description, description=description)
    parser.add_argument("path", type=Path, metavar="FILE")
    parser.set_defaults(handler=run)


def report(bound: Estimate) -> None:
    """Print the individual factors and resulting upper bounds."""
    print(f"States: {bound.states}")
    for name, size in bound.domains:
        print(f"Domain {name}: {size}")
    print(f"Events: {bound.events}")
    print(f"Configuration bound: {bound.configurations}")
    print(f"Dispatch bound: {bound.dispatches}", flush=True)


def run(args: Namespace) -> int:
    """Show bounds for one validated machine."""
    report(estimate(load_machine(args.path)))
    return 0
