"""Report reference state-space bounds."""

from smal.cli.arguments import MachineFile
from smal.cli.display import summary
from smal.cli.loading import load_machine
from smal.core.exploration import Estimate, estimate


def report(bound: Estimate, *, product: bool = False) -> None:
    """Print the individual factors and resulting upper bounds."""
    rows = {
        "States": bound.states,
        **{f"Domain {name}": size for name, size in bound.domains},
        "Events": bound.events,
        "Configuration bound": bound.configurations,
        "Dispatch bound": bound.dispatches,
    }
    if product:
        rows["Product configuration bound"] = bound.configurations**2
    summary("State space", rows)


def run(path: MachineFile) -> None:
    """Estimate the reference state space without exploration."""
    report(estimate(load_machine(path)))
