"""Command-line reporting for machine validation."""

from smal.cli.arguments import MachineFile
from smal.cli.display import message
from smal.cli.loading import load_machine


def run(path: MachineFile) -> None:
    """Check YAML, machine structure, expressions and semantics."""
    load_machine(path)
    message(f"{path}: structure, expressions and semantics valid", "bold green")
