"""Shared command definition."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, TypeVar

from pydantic import BaseModel

from smal.core.render import Output

if TYPE_CHECKING:
    from argparse import Namespace
    from collections.abc import Callable

    from cmd2 import Cmd2ArgumentParser

    from smal.core.context import Runtime
    from smal.core.render import Response

Input = TypeVar("Input", bound=BaseModel)


@dataclass(frozen=True)
class Command(Generic[Input, Output]):
    """A command exposed by a plugin to both frontends."""

    name: str
    provider: str
    description: str
    parser: Callable[[], Cmd2ArgumentParser]
    inputs: type[Input]
    handler: Callable[[Runtime, Input], Response[Output]]
    aliases: tuple[str, ...] = ()

    def execute(self, runtime: Runtime, args: Namespace) -> Response[Output]:
        """Convert the parser namespace once before dispatch."""
        return self.handler(runtime, self.inputs.model_validate(vars(args)))
