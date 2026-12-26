"""Typed arguments shared by the SMAL commands."""

from pathlib import Path
from typing import Annotated

import typer

MachineFile = Annotated[Path, typer.Argument(metavar="FILE", help="SMAL machine file")]
Configurations = Annotated[int, typer.Option(min=1, help="Maximum reachable configurations")]
Dispatches = Annotated[int, typer.Option(min=1, help="Maximum reference dispatches")]
Timeout = Annotated[
    int | None, typer.Option(min=1, metavar="SECONDS", help="Time budget after validation")
]
