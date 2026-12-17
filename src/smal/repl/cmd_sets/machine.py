"""Module defining the `machine` command set for the SMAL REPL."""

from __future__ import annotations  # Until Python 3.14

from pathlib import Path
from typing import TYPE_CHECKING

import cmd2
from pydantic import BaseModel

from smal.repl.cmd_sets.smal_cmd_set import SMALCmdSet
from smal.repl.completers import machine_completer
from smal.repl.helpers import echo_table, get_persistence
from smal.repl.repl_like import REPLLike  # noqa: TC001 - Pydantic requires this at runtime for type validation
from smal.utilities import constants as SMALConstants

if TYPE_CHECKING:
    import argparse

    from smal.schemas.machine import Machine

_machine_parser = cmd2.Cmd2ArgumentParser()
_machine_parser.add_subparsers(title="subcommand", help="subcommand help")

_load_parser = cmd2.Cmd2ArgumentParser()
_load_parser.add_argument("file", type=Path, completer=cmd2.Cmd.path_complete, help="Path to the machine definition file (.smal, .yaml, .yml) to load.")
_load_parser.add_argument("-o", "--overwrite", action="store_true", help="Overwrite the existing machine if it already exists in the cache.")


class LoadArgs(BaseModel):
    """Model describing the arguments to the load command."""

    file: Path
    overwrite: bool = False


_update_parser = cmd2.Cmd2ArgumentParser()
_update_parser.add_argument("name", type=str, completer=machine_completer, help="The name of the machine to update.")


class UpdateArgs(BaseModel):
    """Model describing the arguments to the update command."""

    name: str


_list_parser = cmd2.Cmd2ArgumentParser()

_switch_parser = cmd2.Cmd2ArgumentParser()
_switch_parser.add_argument("name", type=str, completer=machine_completer, help="The name of the machine to switch to.")


class SwitchArgs(BaseModel):
    """Model describing the arguments to the switch command."""

    name: str


class MachineCmdSet(SMALCmdSet):
    """Command set for handling machines in the SMAL REPL."""

    @cmd2.with_argparser(_machine_parser)
    def do_machine(self, args: argparse.Namespace) -> None:
        """Manage SMAL state machines.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        """
        handler = getattr(args, "cmd2_subcommand_func", None)
        if handler is not None:
            handler(args)
        else:
            self._cmd.poutput("No subcommand given.")
            self._cmd.do_help("machine")

    @cmd2.as_subcommand_to("machine", "load", _load_parser, help="Load a SMAL state machine definition")
    def machine_load(self, args: argparse.Namespace) -> None:
        """Load a SMAL state machine either from a file or from the cache if it has already been loaded before.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        Raises:
            RuntimeError: If the `MachineCmdSet` is not registered with a parent cmd2 application.
            TypeError: If the parent application is not of type `REPLLike`.

        """
        parsed_args = LoadArgs.model_validate(vars(args))
        parent_app = self.parent_app
        parsed_args.file = self._cmd.runtime.resources.resolve_input(parsed_args.file, "machines")
        if not parsed_args.file.exists():
            parent_app.print_error(f"File or directory not found: {parsed_args.file}")
            return
        if parsed_args.file.is_dir():
            with parent_app.console.status(f"[bold blue]Searching for SMAL machine definitions under {parsed_args.file}...[/bold blue]"):
                machine_files = sorted(p for ext in SMALConstants.SupportedFileExtensions.all() for p in parsed_args.file.rglob(f"*{ext}") if p.is_file())
            if not machine_files:
                parent_app.print_warning(f"No SMAL machine definition files found under directory: {parsed_args.file}")
                return
            loaded_machines: list[Machine] = []
            for machine_file in machine_files:
                machine_from_file = self._load_machine_from_file(parent_app, machine_file, parsed_args.overwrite)
                if machine_from_file:
                    loaded_machines.append(machine_from_file)
            if not loaded_machines:
                parent_app.print_warning(f"No machines could be loaded from directory: {parsed_args.file}")
                return
            if len(loaded_machines) == 1:
                parent_app.set_active_machine(loaded_machines[0])
                return
            selected_name = self._cmd.select([(m.name, m.name) for m in loaded_machines], prompt="Multiple machines found, select one to make active: ")
            selected_machine = next(m for m in loaded_machines if m.name == selected_name)
            parent_app.set_active_machine(selected_machine)
        else:
            machine_from_file = self._load_machine_from_file(parent_app, parsed_args.file, parsed_args.overwrite)
            if machine_from_file:
                parent_app.set_active_machine(machine_from_file)

    @cmd2.as_subcommand_to("machine", "list", _list_parser, help="List all loaded SMAL state machines")
    def machine_list(self, args: argparse.Namespace) -> None:  # noqa: ARG002 - Unused method argument
        """List all loaded SMAL state machines.

        Args:
            args (argparse.Namespace): The parsed command-line arguments. Unused.

        Raises:
            RuntimeError: If the `MachineCmdSet` is not registered with a parent cmd2 application.

        """
        parent_app = self.parent_app
        persistence = get_persistence()
        resources = self._cmd.runtime.resources.machines
        machine_names = list(persistence.machines.keys())
        if not machine_names and not resources:
            parent_app.print_warning("No loaded machines found.")
            return
        machine_data = [[machine_name, str(persistence.machine_paths.get(machine_name))] for machine_name in machine_names]
        machine_data.extend([key, "workspace"] for key in resources)
        echo_table(
            "Available SMAL Machines",
            ["Name", "Path"],
            machine_data,
            col_metadata={
                "Name": {"style": "cyan"},
                "Path": {"style": "green"},
            },
        )

    @cmd2.as_subcommand_to("machine", "switch", _switch_parser, help="Switch to a different loaded SMAL state machine")
    def machine_switch(self, args: argparse.Namespace) -> None:
        """Switch to a different loaded SMAL state machine.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        Raises:
            RuntimeError: If the `MachineCmdSet` is not registered with a parent cmd2 application.

        """
        parsed_args = SwitchArgs.model_validate(vars(args))
        parent_app = self.parent_app
        try:
            path = self._cmd.runtime.resources.machine_path(parsed_args.name)
            if path is not None:
                machine = self._cmd.runtime.load_machine(path)
                parent_app.set_active_machine(machine)
                parent_app.print_success(f"Switched to machine '{machine.name}'.")
                return
        except Exception as exc:  # noqa: BLE001 - Keep the current selection on machine load failure.
            parent_app.print_error(str(exc))
            return
        persistence = get_persistence()
        machine = persistence.machines.get(parsed_args.name)
        if not machine:
            machine_path = get_persistence().machine_paths.get(parsed_args.name)
            if machine_path:
                machine_from_file = self._load_machine_from_file(parent_app, machine_path, overwrite=True)
                if machine_from_file:
                    parent_app.set_active_machine(machine_from_file)
                    parent_app.print_success(f"Switched to machine '{machine_from_file.name}'.")
                    return
            parent_app.print_error(f"No loaded machine found with name '{parsed_args.name}'.")
            return
        try:
            selected = self._cmd.runtime.cached_machine(machine, persistence.machine_paths.get(parsed_args.name))
        except Exception as exc:  # noqa: BLE001 - Leave the active machine unchanged if policy rejects the cache.
            parent_app.print_error(str(exc))
            return
        parent_app.set_active_machine(selected)
        parent_app.print_success(f"Switched to machine '{machine.name}'.")

    @cmd2.as_subcommand_to("machine", "update", _update_parser, help="Update a loaded SMAL state machine definition from its source file")
    def machine_update(self, args: argparse.Namespace) -> None:
        """Update a loaded SMAL state machine definition from its source file.

        Args:
            args (argparse.Namespace): The parsed command-line arguments.

        """
        parsed_args = UpdateArgs.model_validate(vars(args))
        parent_app = self.parent_app
        persistence = get_persistence()
        machine_path = persistence.machine_paths.get(parsed_args.name)
        if not machine_path or not machine_path.exists():
            parent_app.print_error(f"Cannot update machine '{parsed_args.name}' because its source file is missing or unknown.")
            return
        updated_machine = self._load_machine_from_file(parent_app, machine_path, overwrite=True)
        if updated_machine:
            parent_app.set_active_machine(updated_machine)
            parent_app.print_success(f"Updated machine '{updated_machine.name}' from file '{machine_path}'.")

    def _load_machine_from_file(self, parent_app: REPLLike, file_path: Path, overwrite: bool) -> Machine | None:
        """Load a SMAL state machine definition from a file.

        Args:
            parent_app (REPLLike): The parent REPL application instance.
            file_path (Path): The path to the machine definition file.
            overwrite (bool): Whether to overwrite an existing cached machine definition.

        Returns:
            Machine | None: The loaded machine if successful, or None if an error occurred.

        """
        persistence = get_persistence()
        if not overwrite:
            for name, path in persistence.machine_paths.items():
                if path == file_path and (machine := persistence.machines.get(name)) is not None:
                    try:
                        return self._cmd.runtime.cached_machine(machine, path)
                    except Exception as exc:  # noqa: BLE001 - Report policy failures without changing the selection.
                        parent_app.print_error(str(exc))
                        return None
        with parent_app.console.status(f"[bold blue]Loading machine definition from file {file_path}...[/bold blue]"):
            try:
                machine_from_file = self._cmd.runtime.load_machine(file_path)
                parent_app.print_success(f"Successfully loaded machine definition from file: {file_path}.", omit_heading=True)
                persistence.add_machine(machine_from_file, overwrite=overwrite, save=True)
                if persistence.machine_paths.get(machine_from_file.name) != file_path:
                    persistence.add_machine_path(machine_from_file.name, file_path, overwrite=overwrite, save=True)
                return machine_from_file
            except FileNotFoundError:
                parent_app.print_error(f"File not found: {file_path}")
                return None
            except ValueError as e:
                parent_app.print_error(f"Invalid machine definition file: {file_path}: {e}")
                return None
