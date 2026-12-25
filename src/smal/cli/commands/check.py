"""Check all reachable configurations with explicit resource limits."""

from argparse import Namespace
from pathlib import Path
from shlex import join

from smal.cli.commands.analyze import report
from smal.cli.loading import load_machine
from smal.core.exploration import (
    DEFAULT_CONFIGURATIONS,
    DEFAULT_DISPATCHES,
    Status,
    check,
    estimate,
)


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise ValueError("Expected a positive integer")
    return value


def register(commands) -> None:
    """Register reference property checks."""
    description = "Check invariants, reachability and deadlocks by exhaustive exploration"
    parser = commands.add_parser("check", help=description, description=description)
    parser.add_argument("path", type=Path, metavar="FILE")
    parser.add_argument("--max-configurations", type=_positive, default=DEFAULT_CONFIGURATIONS)
    parser.add_argument("--max-dispatches", type=_positive, default=DEFAULT_DISPATCHES)
    parser.add_argument("--timeout", type=_positive, metavar="SECONDS")
    parser.set_defaults(handler=run)


def run(args: Namespace) -> int:
    """Print the bound before exploration and a replay command for failing traces."""
    machine = load_machine(args.path)
    report(estimate(machine))
    result = check(
        machine,
        max_configurations=args.max_configurations,
        max_dispatches=args.max_dispatches,
        timeout=args.timeout,
    )
    print(f"Reachable configurations: {len(result.predecessors)}")
    print(f"Dispatches: {result.dispatches}")
    for event, count in result.coverage.items():
        print(f"  {event}: {count}")
    print(f"{result.status}: {result.reason}" if result.reason else result.status)
    if result.trace:
        print("Replay:", join(["smal", "simulate", str(args.path), *result.trace]))
    elif result.trace == ():
        print("Failure in the initial configuration (no inputs)")
    return {Status.PASS: 0, Status.FAIL: 1, Status.INCONCLUSIVE: 3}[result.status]
