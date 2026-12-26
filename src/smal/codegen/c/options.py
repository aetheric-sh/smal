"""Configuration for the C11 backend."""

import re
from dataclasses import dataclass
from enum import StrEnum


class DispatchStrategy(StrEnum):
    """Select the C representation of state and event dispatch."""

    TABLE = "table"
    MATRIX = "matrix"
    SWITCH = "switch"


@dataclass(frozen=True, slots=True)
class COptions:
    """Configure the symbol prefix and dispatch implementation."""

    prefix: str | None = None
    dispatch: DispatchStrategy | str = DispatchStrategy.TABLE

    def __post_init__(self) -> None:
        """Require a portable prefix outside C's reserved leading-underscore namespace."""
        object.__setattr__(self, "dispatch", DispatchStrategy(self.dispatch))
        if self.prefix is not None and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", self.prefix):
            raise ValueError("C prefix must match [A-Za-z][A-Za-z0-9_]*")
