"""Expose registered commands through cmd2's native parser and help system."""

from __future__ import annotations

from typing import TYPE_CHECKING

import cmd2

if TYPE_CHECKING:
    from argparse import Namespace
    from collections.abc import Callable

    from smal.core.command import Command
    from smal.core.context import Runtime


def _method(runtime: Runtime, command: Command, name: str) -> Callable:
    def dispatch(self: cmd2.CommandSet, args: Namespace) -> None:
        # Workspace changes may unregister this command set during dispatch.
        app = self._cmd
        result = command.execute(runtime, args)
        app.poutput(result.render(getattr(app, "runtime", runtime).output_format))

    dispatch.__name__ = f"do_{name}"
    # cmd2 keys its parser cache by module and qualified name.
    dispatch.__qualname__ = f"RegisteredCommands.{dispatch.__name__}"
    dispatch.__doc__ = command.description
    return cmd2.with_argparser(command.parser())(dispatch)


def registered_commands(runtime: Runtime) -> cmd2.CommandSet:
    """Build a session-specific command set with one method per command."""
    methods = {
        f"do_{name}": _method(runtime, cmd, name)
        for cmd in runtime.commands.commands()
        if not (cmd.provider == "devices" and cmd.name in {"connect", "msg", "debug"})
        for name in (cmd.name, *cmd.aliases)
    }
    return type("RegisteredCommands", (cmd2.CommandSet,), methods)()
