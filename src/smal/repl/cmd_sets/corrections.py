"""Module defining the `corrections` command set for the SMAL REPL."""

from __future__ import annotations  # Until Python 3.14

from typing import TYPE_CHECKING

import cmd2
from pydantic import BaseModel

from smal.repl.cmd_sets.smal_cmd_set import SMALCmdSet
from smal.repl.completers import correction_completer
from smal.repl.helpers import echo_table, get_persistence
from smal.utilities.corrections import ALL_CORRECTIONS

if TYPE_CHECKING:
    import argparse

_corrections_parser = cmd2.Cmd2ArgumentParser()
_corrections_parser.add_subparsers(title="subcommand", help="subcommand help")

_list_parser = cmd2.Cmd2ArgumentParser()

_enable_parser = cmd2.Cmd2ArgumentParser()
_enable_parser.add_argument("name", type=str, completer=correction_completer, help="The name of the correction to enable, or 'all' to enable all.")


class EnableArgs(BaseModel):
    """Model describing the arguments to the enable command."""

    name: str


_disable_parser = cmd2.Cmd2ArgumentParser()
_disable_parser.add_argument("name", type=str, completer=correction_completer, help="The name of the correction to disable, or 'all' to disable all.")


class DisableArgs(BaseModel):
    """Model describing the arguments to the disable command."""

    name: str


class CorrectionsCmdSet(SMALCmdSet):
    """Command set for handling corrections in the SMAL REPL."""

    def _warn_if_overridden(self, name: str) -> None:
        manifest = self._cmd.runtime.manifest
        if manifest and any(
            manifest.settings.corrections.resolve(item.name) != "inherit" for item in ALL_CORRECTIONS if name.lower() == "all" or item.name == name
        ):
            self.parent_app.print_warning("Personal settings saved. Workspace policy still takes precedence.")

    @cmd2.with_argparser(_corrections_parser)
    def do_corrections(self, args: argparse.Namespace) -> None:
        """Manage SMAL state machine corrections.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        """
        handler = getattr(args, "cmd2_subcommand_func", None)
        if handler is not None:
            handler(args)
        else:
            self._cmd.poutput("No subcommand given.")
            self._cmd.do_help("corrections")

    @cmd2.as_subcommand_to("corrections", "enable", _enable_parser, help="Enable 1 or more corrections to be applied.")
    def corrections_enable(self, args: argparse.Namespace) -> None:
        """Enable 1 or more corrections to be applied to the active SMAL machine.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        Raises:
            RuntimeError: If the `CorrectionsCmdSet` is not registered with a parent cmd2 application.

        """
        parsed_args = EnableArgs.model_validate(vars(args))
        parent_app = self.parent_app
        persistence = get_persistence()
        if parsed_args.name.lower() == "all":
            for c in ALL_CORRECTIONS:
                persistence.enable_correction(c.name, True, write_to_file=False)
            parent_app.print_success("All corrections have been enabled.")
        else:
            correction = next((c for c in ALL_CORRECTIONS if c.name == parsed_args.name), None)
            if correction is None:
                parent_app.print_error(f"Unknown correction '{parsed_args.name}'. Run the `smal corrections` command for list of valid corrections.")
                return
            persistence.enable_correction(correction.name, True, write_to_file=False)
            parent_app.print_success(f"Correction '{correction.name}' has been enabled.")
        persistence.save()
        self._warn_if_overridden(parsed_args.name)

    @cmd2.as_subcommand_to("corrections", "disable", _disable_parser, help="Disable 1 or more corrections from being applied.")
    def corrections_disable(self, args: argparse.Namespace) -> None:
        """Disable 1 or more corrections from being applied to the active SMAL state machine.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        Raises:
            RuntimeError: If the `CorrectionsCmdSet` is not registered with a parent cmd2 application.

        """
        parsed_args = DisableArgs.model_validate(vars(args))
        parent_app = self.parent_app
        persistence = get_persistence()
        if parsed_args.name.lower() == "all":
            for c in ALL_CORRECTIONS:
                persistence.enable_correction(c.name, False, write_to_file=False)
            parent_app.print_success("All corrections have been disabled.")
        else:
            correction = next((c for c in ALL_CORRECTIONS if c.name == parsed_args.name), None)
            if correction is None:
                parent_app.print_error(f"Unknown correction '{parsed_args.name}'. Run the `smal corrections` command for list of valid corrections.")
                return
            persistence.enable_correction(correction.name, False, write_to_file=False)
            parent_app.print_success(f"Correction '{correction.name}' has been disabled.")
        persistence.save()
        self._warn_if_overridden(parsed_args.name)

    @cmd2.as_subcommand_to(
        "corrections",
        "list",
        _list_parser,
        help="List all corrections that SMAL can apply to state machines. Invoking `smal corrections` invokes this as well.",
    )
    def corrections_list(self, args: argparse.Namespace) -> None:  # noqa: ARG002 - Unused method argument
        """List all available corrections in the SMAL corrections set and their statuses.

        Args:
            args (argparse.Namespace): The parsed command-line arguments. Unused.

        """
        persistence = get_persistence()
        manifest = self._cmd.runtime.manifest
        policy = manifest.settings.corrections if manifest else None
        corrections_data = [
            [item.name, str(persistence.corrections.get(item.name, False)), policy.resolve(item.name) if policy else "inherit", item.description]
            for item in ALL_CORRECTIONS
        ]
        echo_table(
            "SMAL Corrections",
            ["Name", "Personal", "Workspace", "Description"],
            corrections_data,
            col_metadata={
                "Name": {"style": "cyan"},
                "Personal": {"style": "green"},
                "Workspace": {"style": "magenta"},
                "Description": {"style": "yellow"},
            },
        )
