"""Module defining the `msg` command set for the SMAL REPL."""

from __future__ import annotations  # Until Python 3.14

from typing import TYPE_CHECKING, Any

import cmd2
from pydantic import BaseModel

from smal.plugins import MessagingDevice
from smal.plugins.bundled.devices import add_operation_args
from smal.repl.cmd_sets.smal_cmd_set import SMALCmdSet
from smal.repl.completers import module_completer
from smal.repl.helpers import get_persistence, parse_params

if TYPE_CHECKING:
    import argparse

    from smal.repl.repl_like import REPLLike

_msg_parser = cmd2.Cmd2ArgumentParser()
_msg_parser.add_subparsers(title="subcommand", help="subcommand help")

_send_parser = cmd2.Cmd2ArgumentParser()
_send_parser.add_argument("-m", "--module", type=str, completer=module_completer, help="The target module to use for sending the message.")
add_operation_args(_send_parser, "send")


class SendArgs(BaseModel):
    """Model describing the arguments to the send command."""

    content: str
    module: str | None = None
    param: list[tuple[str, Any]] | None = None


class MsgCmdSet(SMALCmdSet):
    """Command set for the `msg` command."""

    @cmd2.with_argparser(_msg_parser)
    def do_msg(self, args: argparse.Namespace) -> None:
        """Manage SMAL messages.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        """
        handler = getattr(args, "cmd2_subcommand_func", None)
        if handler is not None:
            handler(args)
        else:
            self._cmd.poutput("No subcommand given.")
            self._cmd.do_help("msg")

    @cmd2.as_subcommand_to("msg", "send", _send_parser, help="Send a message to the actively connected SMAL device.")
    def msg_send(self, args: argparse.Namespace) -> None:
        """Send a message to the actively connected SMAL device.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        """
        runtime = self._cmd.runtime
        if args.target is not None or runtime.active_target is not None or runtime.active_connection is None:
            if args.module is not None:
                self.parent_app.print_error("Module overrides require a direct module connection.")
                return
            self._cmd.dispatch_registered("msg", args)
            return
        parsed_args = SendArgs.model_validate(vars(args))
        parent_app = self.parent_app
        extra_kwargs = parse_params(parsed_args.param or [])
        retval = send_message(parent_app, parsed_args.content, module=parsed_args.module, **extra_kwargs)
        if retval is not None:
            parent_app.print_msg(f"{retval}")


def send_message(parent_app: REPLLike, content: str, module: str | None = None, **extra_kwargs: Any) -> Any:
    """Send a message to the actively connected SMAL device using the active (or given) module.

    Args:
        parent_app (REPLLike): The parent REPL application.
        content (str): The content of the message to send to the actively connected SMAL device.
        module (str | None): The name of a cached module to switch to before sending, if any.
        **extra_kwargs (Any): Additional keyword arguments to pass to the module's send function.

    Returns:
        Any: The response from the device after sending the message, if any.

    """
    if parent_app.active_connection is None or not parent_app.active_connection.is_connected:
        parent_app.print_error("No active connection found. Please connect to a device first using the `connect` command.")
        return None
    if parent_app.active_connection.target is not None:
        device = parent_app.active_connection.device
        if module is not None:
            parent_app.print_error("Cannot override a workspace target with a module.")
            return None
        if not isinstance(device, MessagingDevice):
            parent_app.print_error("This target does not support messaging.")
            return None
        try:
            return device.send(content, **extra_kwargs)
        except Exception as exc:  # noqa: BLE001 - Report device errors without ending the session.
            parent_app.print_error(f"Failed to send message: {exc}")
            return None
    if module is not None:
        module_path = get_persistence().modules.get(module)
        if module_path is None:
            parent_app.print_error(f"Module '{module}' not found in persistence. Please load the module first using the `module load` command.")
            return None
        parent_app.set_active_module(module_path)
    if parent_app.active_module is None:
        parent_app.print_error(
            "No active module found. Please load a module first using the `module load` command or provide one to this command with the `-m` option.",
        )
        return None
    send_msg_fn = parent_app.active_module.send_msg_fn
    if send_msg_fn is None:
        parent_app.print_error(f"The active module '{parent_app.active_module.filepath}' does not support a sending messages.")
        return None
    try:
        return send_msg_fn(parent_app.active_connection.device, content, **extra_kwargs)
    except Exception as e:  # noqa: BLE001 - Catching all exceptions to provide user feedback in the REPL.
        parent_app.print_error(f"Error during send_msg function execution: {e}")
        return None
