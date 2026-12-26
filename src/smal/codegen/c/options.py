"""Configuration for the switch-based C11 backend."""

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class COptions:
    """Override the machine-derived C symbol prefix, excluding its separator."""

    prefix: str | None = None

    def __post_init__(self) -> None:
        """Require a portable prefix outside C's reserved leading-underscore namespace."""
        if self.prefix is not None and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", self.prefix):
            raise ValueError("C prefix must match [A-Za-z][A-Za-z0-9_]*")
