"""Check all reachable configurations with explicit resource limits."""

from argparse import ArgumentParser, Namespace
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
    add_limits(parser)
    parser.set_defaults(handler=run)


def add_limits(parser: ArgumentParser) -> None:
    """Share exploration arguments between check and verify."""
    parser.add_argument("path", type=Path, metavar="FILE")
    parser.add_argument("--max-configurations", type=_positive, default=DEFAULT_CONFIGURATIONS)
    parser.add_argument("--max-dispatches", type=_positive, default=DEFAULT_DISPATCHES)
    parser.add_argument("--timeout", type=_positive, metavar="SECONDS")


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
    return outcome(args.path, result.status, result.reason, result.trace)


def outcome(path: Path, status: Status, reason: str, trace: tuple[str, ...] | None) -> int:
    """Print the terminal result and an optional shortest reference replay."""
    print(f"{status}: {reason}" if reason else status)
    if trace:
        print("Replay:", join(["smal", "simulate", str(path), *trace]))
    elif trace == ():
        print("Failure in the initial configuration (no inputs)")
    return {Status.PASS: 0, Status.FAIL: 1, Status.INCONCLUSIVE: 3}[status]
