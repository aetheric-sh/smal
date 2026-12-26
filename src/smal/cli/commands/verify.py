"""Verify generated C against the reference interpreter."""

from argparse import Namespace

from smal.cli.commands.analyze import report
from smal.cli.commands.check import add_limits, outcome
from smal.cli.loading import load_machine
from smal.core.exploration import Status, estimate
from smal.verification import verify


def register(commands) -> None:
    """Register the exhaustive C verification pipeline."""
    description = "Compare generated C11 and sanitized C with the reference interpreter"
    parser = commands.add_parser("verify", help=description, description=description)
    add_limits(parser)
    parser.set_defaults(handler=run)


def run(args: Namespace) -> int:
    """Report bounds before exploration and print the verification result."""
    machine = load_machine(args.path)
    bound = estimate(machine)
    report(bound)
    print(f"Product configuration bound: {bound.configurations**2}", flush=True)
    result = verify(
        machine,
        max_configurations=args.max_configurations,
        max_dispatches=args.max_dispatches,
        timeout=args.timeout,
    )
    print(f"Reachable configurations: {len(result.reference.predecessors)}")
    print(f"Reference dispatches: {result.reference.dispatches}")
    if result.status is Status.PASS:
        print("Deterministic C generation, C11 and ASan/UBSan comparisons complete")
    return outcome(args.path, result.status, result.reason, result.trace)
