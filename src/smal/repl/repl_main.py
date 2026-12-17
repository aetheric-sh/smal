"""Module defining the main entrypoint for the SMAL REPL."""

from __future__ import annotations  # Until Python 3.14

import contextlib
import platform
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

import cmd2
from pydantic import BaseModel
from rich.console import Console

from smal.core.context import Runtime, create_runtime
from smal.repl.cmd_sets.registered import registered_commands
from smal.repl.cmd_sets import (
    AliasCmdSet,
    CodeCmdSet,
    CorrectionsCmdSet,
    DebugCmdSet,
    DiagramCmdSet,
    LogCmdSet,
    MachineCmdSet,
    ModuleCmdSet,
    MsgCmdSet,
    PersistenceCmdSet,
    RulesCmdSet,
    ScriptCmdSet,
)
from smal.repl.cmd_sets.smal_cmd_set import SMALCmdSet
from smal.repl.connection import DeviceConnection
from smal.repl.helpers import (
    echo_list,
    get_fn_from_module,
    get_persistence,
    get_variable_from_module,
    import_external_module_from_file,
    parse_key_value,
    parse_params,
    reset_persistence_cache,
)
from smal.repl.repl_logger import SMALLogger
from smal.repl.target_module import TargetModule
from smal.utilities import constants as SMALConstants
from smal.utilities.persistence import SMALPersistence

if TYPE_CHECKING:
    import argparse

    from smal.repl.target_api import ConnectFn, HarvestFn, SendMsgFn
    from smal.schemas.state_machine import StateMachine

_connect_parser = cmd2.Cmd2ArgumentParser()
_source = _connect_parser.add_mutually_exclusive_group()
_source.add_argument("target", nargs="?", help="Workspace target name.")
_source.add_argument(
    "-m",
    "--module",
    type=Path,
    completer=cmd2.Cmd.path_complete,
    help="The path to the module containing the connect function for your device.",
)
_connect_parser.add_argument(
    "-p",
    "--param",
    action="append",
    type=parse_key_value,
    help="Repeatable key=value pair (e.g., -p key1=value1 -p key2=value2) to pass additional parameters to the connect function.",
)


class ConnectArgs(BaseModel):
    """Model describing the arguments to the connect command."""

    target: str | None = None
    module: Path | None = None
    param: list[tuple[str, Any]] | None = None


_cinfo_parser = cmd2.Cmd2ArgumentParser()

_disconnect_parser = cmd2.Cmd2ArgumentParser()
_disconnect_parser.add_argument(
    "-p",
    "--param",
    action="append",
    type=parse_key_value,
    help="Repeatable key=value pair (e.g., -p key1=value1 -p key2=value2) to pass additional parameters to the disconnect function.",
)


class DisconnectArgs(BaseModel):
    """Model describing the arguments to the disconnect command."""

    param: list[tuple[str, Any]] | None = None


_clean_parser = cmd2.Cmd2ArgumentParser()
_clean_parser.add_argument(
    "-y",
    "--yes",
    action="store_true",
    help="Automatically confirm the removal of all files within the application data directory without prompting for confirmation.",
)
_clean_parser.add_argument(
    "-d",
    "--del-dir",
    action="store_true",
    help="Delete the application data directory itself after cleaning its contents.",
)


class CleanArgs(BaseModel):
    """Model describing the arguments to the clean command."""

    yes: bool = False
    del_dir: bool = False


class SMALREPL(cmd2.Cmd):
    """Class defining the main REPL for the SMAL tool."""

    BUILTIN_COMMAND_SETS = (
        AliasCmdSet,
        CodeCmdSet,
        CorrectionsCmdSet,
        DebugCmdSet,
        DiagramCmdSet,
        LogCmdSet,
        MachineCmdSet,
        ModuleCmdSet,
        MsgCmdSet,
        PersistenceCmdSet,
        RulesCmdSet,
        ScriptCmdSet,
    )
    prompt = f"{SMALConstants.REPL_NAME}> "
    intro = f"Welcome to the {SMALConstants.APP_NAME_FULL} REPL. Type ? to list commands."

    def __init__(
        self,
        *args: Any,
        runtime: Runtime | None = None,
        module_metadata: dict[str, Any] | None = None,
        module_load_on_init: str | Path | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the SMAL REPL."""
        # Persist command history across sessions alongside the rest of SMAL's app data, so it survives restarts
        # (and is cleared along with everything else by the `clean` command). Callers may override this.
        kwargs.setdefault("persistent_history_file", str(SMALPersistence.DEFAULT_PATH.parent / "history.dat"))
        kwargs.setdefault("allow_cli_args", False)
        self.runtime = runtime or create_runtime()
        super().__init__(*args, **kwargs)
        # Restore aliases persisted by a previous session's `alias save` so they're immediately usable.
        for name, tokens in get_persistence().aliases.items():
            self.aliases[name] = " ".join(tokens)
        self._active_machine: StateMachine | None = None  # Placeholder for the active machine object
        self._active_connection: DeviceConnection | None = None  # Placeholder for the active connection object
        self._active_module: TargetModule | None = None  # Placeholder for the active module
        self._origin_command: str | None = None
        self._console = Console()
        self._logger = SMALLogger(self._console)
        self._module_cmd_sets: dict[Path, list[SMALCmdSet]] = {}
        self._module_metadata: dict[str, Any] = module_metadata or {}
        for command_set in self.BUILTIN_COMMAND_SETS:
            self.register_command_set(command_set())
        self.register_command_set(registered_commands(self.runtime))
        if module_load_on_init is not None:
            self.set_active_module(module_load_on_init)
        self._update_prompt()

    def postloop(self) -> None:
        """Dispose of the logger's handlers once the command loop exits, regardless of how it stopped.

        Unlike `do_exit`/`do_EOF`, this hook runs no matter which command (or exception) ended the loop, so
        it's the one place that reliably closes the log file handle before the process exits.
        """
        if self._active_connection is not None and self._active_connection.is_connected:
            self._disconnect_from_device()
        self._logger.close()
        super().postloop()

    def precmd(self, line: cmd2.Statement | str) -> cmd2.Statement | str:
        """Capture the original command line before cmd2 dispatches it."""
        self._origin_command = line.raw if isinstance(line, cmd2.Statement) else line
        return super().precmd(line)

    def postcmd(self, stop: bool, statement: cmd2.Statement | str) -> bool:
        """Refresh the prompt after each command so it reflects the current connection/machine state.

        Also persists aliases after any `alias` command (e.g. `alias create`/`alias delete`), so changes to
        `self.aliases` survive across sessions without requiring an explicit save step.

        Args:
            stop (bool): Whether the command loop should stop.
            statement (cmd2.Statement | str): The statement that was executed.

        Returns:
            bool: The unmodified `stop` value.

        """
        self._update_prompt()
        if getattr(statement, "command", None) == "alias":
            self._persist_aliases()
        return super().postcmd(stop, statement)

    @cmd2.with_argparser(_cinfo_parser)
    def do_cinfo(self, args: argparse.Namespace) -> None:  # noqa: ARG002 - Unused method argument
        """Display information about the current device connection.

        Args:
            args (argparse.Namespace): The parsed command-line arguments (not used in this command).

        """
        if self._active_connection is None or not self._active_connection.is_connected:
            self.console.print("[bold red]No active device connection.[/bold red]")
            return
        self.console.print(f"[bold green]Active device connection:[/bold green] {self._active_connection.name}")
        self.console.print("[bold magenta]Connection details:[/bold magenta]")
        self.console.print(self._active_connection.connection_details_str or "[bold yellow]No connection details available.[/bold yellow]")

    @cmd2.with_argparser(_clean_parser)
    def do_clean(self, args: argparse.Namespace) -> None:
        """Clean the SMAL persisted application data directory.

        Args:
            args (argparse.Namespace): The parsed command-line arguments containing the confirmation flag.

        """
        parsed_args = CleanArgs.model_validate(vars(args))
        app_dir = SMALPersistence.DEFAULT_PATH.parent
        if not app_dir.exists():
            self.console.print("[bold yellow]Nothing to clean — no application data directory found.[/bold yellow]")
            return
        if not parsed_args.yes:
            confirmation = self.read_input(cmd2.stylize(f"Are you sure you want to delete the application data directory at {app_dir}? [y/N] ", "bold yellow"))
            if confirmation.strip().lower() not in {"y", "yes"}:
                self.console.print("[bold yellow]Cancelled — application data directory was not removed.[/bold yellow]")
                return
        # The logger's FileHandler keeps smal.log open for the lifetime of the REPL session, which would
        # otherwise make its unlink() in SMALPersistence.clean() fail (most visibly on Windows, where open
        # files can't be deleted). Close it first, then reopen a fresh logger so logging keeps working
        # afterward. Unless the whole directory is going away, preserve the log file itself rather than
        # wiping it — a `clean` of just the persisted data shouldn't cost the user their log history.
        self._logger.close()
        try:
            exclude = None if parsed_args.del_dir else {self._logger.log_path.name}
            SMALPersistence.clean(del_dir=parsed_args.del_dir, exclude=exclude)
        finally:
            self._logger = SMALLogger(self._console)
        reset_persistence_cache()
        self.console.print(f"[bold green]Removed application data directory: {app_dir}[/bold green]")

    def do_targets(self, args: cmd2.Statement) -> None:
        """List available workspace targets and their providers."""
        if args.strip() not in ("", "list"):
            self.print_error("Usage: targets list")
            return
        if not self.runtime.targets:
            self.poutput("No workspace targets available.")
        for name, target in self.runtime.targets.items():
            self.poutput(f"{name} ({target.plugin})")

    @cmd2.with_argparser(_connect_parser)
    def do_connect(self, args: argparse.Namespace) -> None:
        """Connect to an arbitrary device.

        Args:
            args (argparse.Namespace): The parsed command-line arguments containing the module path and optional keyword arguments for the connect function.

        """
        if self._active_connection is not None and self._active_connection.is_connected:
            self.console.print(
                f"[bold red]Already connected to device: {self._active_connection.name}. Disconnect first with the `disconnect` command.[/bold red]",
            )
            return
        parsed_args = ConnectArgs.model_validate(vars(args))
        try:
            extra_kwargs: dict[str, Any] = parse_params(parsed_args.param or [])
        except ValueError as e:
            self.print_error(f"Failed to process connection arguments: {e}")
            return
        try:
            if parsed_args.target is not None:
                target = self.runtime.targets.get(parsed_args.target)
                if target is None:
                    self.print_error(f"Workspace target {parsed_args.target!r} is unavailable.")
                    return
                device = target.connect(**extra_kwargs)
                try:
                    self._active_connection = DeviceConnection(name=device.get_name(), device=device, target=parsed_args.target)
                except Exception:
                    device.disconnect()
                    raise
                self.print_success(f"Connected to device: {self._active_connection.name}")
                return
            module = args.module or (self._active_module.filepath if self._active_module else None)
            self.console.print(f"[bold blue]Attempting connection to device using module {module}...[/bold blue]")
            self._active_connection = DeviceConnection.create(self, self._active_module, args.module, **extra_kwargs)
            if self._active_connection is not None:
                self.print_success(f"Connected to device: {self._active_connection.name}")
            else:
                self.print_error("Connection failed. No device returned.")
        except Exception as e:  # noqa: BLE001 - Broad exception caught for user-facing error handling
            self.print_error(f"{e}")

    @cmd2.with_argparser(_disconnect_parser)
    def do_disconnect(self, args: argparse.Namespace) -> None:
        """Disconnect from the active device connection, if there is one.

        Args:
            args (argparse.Namespace): The parsed command-line arguments containing optional keyword arguments for the disconnect function.

        """
        parsed_args = DisconnectArgs.model_validate(vars(args))
        try:
            extra_kwargs: dict[str, Any] = parse_params(parsed_args.param or [])
        except ValueError as e:
            self.print_error(f"Failed to process disconnection arguments: {e}")
            return
        self._disconnect_from_device(**extra_kwargs)

    def do_EOF(self, arg: str) -> bool:  # noqa: ARG002 - Unused method argument
        """Exit the REPL on EOF (Ctrl+D).

        Args:
            arg (str): Unused argument.

        Returns:
            bool: True if the REPL should exit, False otherwise.

        """
        self.console.print("\n[bold blue] EOF (Ctrl+D) detected, exiting SMAL REPL...[/bold blue]")
        self._disconnect_from_device()
        return True

    def do_exit(self, arg: str) -> bool:  # noqa: ARG002 - Unused method argument
        """Exit the REPL.

        Args:
            arg (str): Unused argument.

        Returns:
            bool: True if the REPL should exit, False otherwise.

        """
        self._disconnect_from_device()
        return True

    def do_graphviz(self, arg: str) -> None:  # noqa: ARG002 - Unused method argument
        """Check for Graphviz installation and provide installation instructions if not found.

        Args:
            arg (str): Unused argument.

        """
        with self.console.status("[bold blue]Checking for Graphviz (`dot`) installation...[/bold blue]"):
            dot_path = shutil.which("dot")
            if dot_path:
                self.console.print(f"✅ [green]Graphviz is already installed[/green] at: [cyan]{dot_path}[/cyan]")
                return
            self.console.print("❌ [red]Graphviz not found.[/red]")
            system = platform.system()
            match system:
                case "Windows":
                    self.console.print("➡️  [bold]Windows detected[/bold].")
                    self.console.print("Install Graphviz using the official installer:")
                    self.console.print("[cyan]https://graphviz.org/download/[/cyan]")
                    echo_list(
                        "Recommended",
                        ["Download the 'Graphviz Windows Installer (EXE)'", "Run it and check 'Add Graphviz to the system PATH'"],
                        tab_size=4,
                    )
                case "Darwin":
                    self.console.print("➡️  [bold]macOS detected[/bold].")
                    echo_list("Install Graphviz with Homebrew", ["[code]brew install graphviz[/code]"], tab_size=4, bold_header=False)
                    echo_list("Or download from", ["https://graphviz.org/download/"], tab_size=4, bold_header=False)
                    if shutil.which("brew"):
                        self.console.print("🍺  [green]Homebrew detected[/green] — running install command...")
                        subprocess.run(["brew", "install", "graphviz"], check=True)
                case "Linux":
                    self.console.print("➡️  [bold]Linux detected[/bold].")
                    echo_list(
                        "Install Graphviz using your package manager",
                        [
                            "Debian/Ubuntu: [code]sudo apt install graphviz[/code]",
                            "Fedora: [code]sudo dnf install graphviz[/code]",
                            "Arch: [code]sudo pacman -S graphviz[/code]",
                        ],
                        tab_size=4,
                        bold_header=False,
                    )
                    echo_list("Or download from", ["https://graphviz.org/download/"], tab_size=4, bold_header=False)
                case _:
                    self.console.print(f"⚠️  [yellow]Unsupported OS[/yellow]: {system}")
                    echo_list("Please install Graphviz manually from", ["https://graphviz.org/download/"], tab_size=4, bold_header=False)
            echo_list("Once installed, verify your installation with", ["[code]dot -V[/code]"], tab_size=4, bold_header=False)

    @property
    def active_connection(self) -> DeviceConnection | None:
        """Get the currently active device connection.

        Returns:
            DeviceConnection | None: The currently active device connection, or None if no connection is active.

        """
        return self._active_connection

    @property
    def active_machine(self) -> StateMachine | None:
        """Get the currently active state machine.

        Returns:
            StateMachine | None: The currently active state machine, or None if no machine is active.

        """
        return self._active_machine

    @property
    def active_module(self) -> TargetModule | None:
        """Get the currently active module for the REPL.

        Returns:
            TargetModule | None: The currently active module, or None if no module is active.

        """
        return self._active_module

    @property
    def origin_command(self) -> str | None:
        """Get the raw command line currently being executed."""
        return self._origin_command

    @property
    def console(self) -> Console:
        """Get the rich console for the REPL.

        Returns:
            Console: The rich console object.

        """
        return self._console

    @property
    def logger(self) -> SMALLogger:
        """Get the leveled logger for the REPL.

        Returns:
            SMALLogger: The leveled logger, which mirrors records to both the terminal and a persistent log file.

        """
        return self._logger

    @property
    def module_cmd_sets(self) -> list[SMALCmdSet]:
        """Get the list of module command sets registered with the REPL.

        Returns:
            list[SMALCmdSet]: The list of module command sets.

        """
        if self.active_module is None:
            return []
        return self._module_cmd_sets.get(self.active_module.filepath, [])

    @property
    def repl_name(self) -> str:
        """Get the name of the REPL.

        Returns:
            str: The name of the REPL.

        """
        return self._module_metadata.get("repl_name", SMALConstants.REPL_NAME)

    @property
    def utilizes_state_machines(self) -> bool:
        """Get whether or not the REPL utilizes state machines.

        Returns:
            bool: True if the REPL utilizes state machines, False otherwise.

        """
        return self._module_metadata.get("utilizes_state_machines", True)

    def print_error(self, message: str, prefix: str | None = None, omit_heading: bool = False) -> None:
        """Print an error message to the console.

        Args:
            message (str): The error message to print.
            prefix (str | None): An optional prefix for the message. If provided, it will be displayed before the message.
            omit_heading (bool): If True, the "Error: " heading will be omitted from the message.

        """
        msg = f"{prefix + ' ' if prefix else ''}[bold red]{'Error: ' if not omit_heading else ''}{message}[/bold red]"
        self.console.print(msg)

    def print_msg(self, message: str) -> None:
        """Print a message to the console.

        Args:
            message (str): The message to print.

        """
        self.console.print(message)

    def print_success(self, message: str, prefix: str | None = None, omit_heading: bool = False) -> None:
        """Print a success message to the console.

        Args:
            message (str): The success message to print.
            prefix (str | None): An optional prefix for the message. If provided, it will be displayed before the message.
            omit_heading (bool): If True, the "Success: " heading will be omitted from the message.

        """
        msg = f"{prefix + ' ' if prefix else ''}[bold green]{'Success: ' if not omit_heading else ''}{message}[/bold green]"
        self.console.print(msg)

    def print_warning(self, message: str, prefix: str | None = None, omit_heading: bool = False) -> None:
        """Print a warning message to the console.

        Args:
            message (str): The warning message to print.
            prefix (str | None): An optional prefix for the message. If provided, it will be displayed before the message.
            omit_heading (bool): If True, the "Warning: " heading will be omitted from the message.

        """
        msg = f"{prefix + ' ' if prefix else ''}[bold yellow]{'Warning: ' if not omit_heading else ''}{message}[/bold yellow]"
        self.console.print(msg)

    def set_active_machine(self, machine: StateMachine) -> None:
        """Set the currently active state machine.

        Args:
            machine (StateMachine): The state machine to set as active.

        """
        self._active_machine = machine

    def set_active_module(self, module_file: Path) -> None:
        """Set the active module for the REPL.

        Args:
            module_file (Path): The path to the module file to set as active.

        """
        if not module_file.is_file():
            self.print_error(f"Module file not found: {module_file}")
            return
        # The module's top-level code is only executed once here (via a single import), and `_active_module` is
        # only reassigned once the module has been fully validated below — so a malformed module (e.g. missing
        # `harvest`) leaves the previously active module (if any) intact instead of corrupting it into a bare Path.
        try:
            fn_module = import_external_module_from_file(module_file, "smal_target_module")
            connect_fn: ConnectFn = get_fn_from_module(fn_module, module_file, "connect")
            harvest_fn: HarvestFn = get_fn_from_module(fn_module, module_file, "harvest")
            for cmd_set in self._module_cmd_sets.get(module_file, []):
                self.unregister_command_set(cmd_set)
            self._module_cmd_sets[module_file] = get_variable_from_module(fn_module, module_file, "CMD_SETS", default_value=[], raise_on_missing=False)
            mmd = get_variable_from_module(fn_module, module_file, "SMAL_METADATA", default_value={}, raise_on_missing=False)
            if mmd:
                self.set_module_metadata(mmd)
        except (ImportError, AttributeError, TypeError) as e:
            self.print_error(f"Failed to load module {module_file}: {e}")
            return
        # We first de-register existing cmd sets from the previously active module, if any
        if self._active_module is not None:
            previous_module_file = self._active_module.filepath
            if previous_module_file in self._module_cmd_sets:
                for cmd_set in self._module_cmd_sets[previous_module_file]:
                    self.unregister_command_set(cmd_set)
        send_msg_fn: SendMsgFn | None = None
        # send_msg is an optional function, so we can ignore if it's not present
        with contextlib.suppress(AttributeError):
            send_msg_fn = get_fn_from_module(fn_module, module_file, "send_msg")
        self._active_module = TargetModule(filepath=module_file, connect_fn=connect_fn, harvest_fn=harvest_fn, send_msg_fn=send_msg_fn)
        # registering external cmd sets is optional, so we can ignore it if it's not present
        with contextlib.suppress(AttributeError):
            external_cmd_sets = self._module_cmd_sets.get(module_file, [])
            for external_cmd_set in external_cmd_sets:
                if not isinstance(external_cmd_set, SMALCmdSet):
                    raise TypeError(f"Expected an instance of SMALCmdSet, but got {type(external_cmd_set).__name__}.")
                self.register_command_set(external_cmd_set)
        self.print_success(f"Active module set to: {module_file}", omit_heading=True)

    def set_module_metadata(self, metadata: dict[str, Any]) -> None:
        """Set the module metadata for the REPL."""
        self._module_metadata = metadata

    def _disconnect_from_device(self, **kwargs: Any) -> None:
        if self._active_connection is None or not self._active_connection.is_connected:
            self.console.print("[bold green]No active device connection to disconnect from.[/bold green]")
            return
        device_name = self._active_connection.name
        self.print_warning(f"Active device connection detected, attempting to disconnect {device_name}...")
        try:
            with self.console.status(f"[bold blue]Disconnecting from device {device_name}...[/bold blue]"):
                if self._active_connection.disconnect(**kwargs):
                    self.print_success(f"Successfully disconnected from device {device_name}.")
                else:
                    self.print_error(f"Failed to disconnect from device {device_name}.")
        except Exception as e:  # noqa: BLE001 - Broad exception caught for user-facing error handling
            self.print_error(f"Error occurred while disconnecting from device {device_name}: {e}.")

    def _persist_history(self) -> None:
        """Persist command history to disk, recreating the parent directory if `clean --del-dir` removed it.

        cmd2 registers this method with `atexit` unconditionally, so if the application data directory was
        deleted (e.g. via the `clean` command) before the REPL exits, the write would otherwise fail with
        FileNotFoundError.
        """
        if self.persistent_history_file:
            Path(self.persistent_history_file).parent.mkdir(parents=True, exist_ok=True)
        super()._persist_history()

    def _persist_aliases(self) -> None:
        """Mirror the current in-memory aliases to persistence so they're restored on the next session."""
        persistence = get_persistence()
        persistence.aliases = {name: value.split() for name, value in self.aliases.items()}
        persistence.save()

    def _update_prompt(self) -> None:
        """Update the prompt with the active connection, machine, and module."""
        stylized_connection_str = self._active_connection.connection_info_str if self._active_connection else cmd2.stylize("disconnected", "bold red")
        stylized_machine_str = cmd2.stylize(self._active_machine.name, "bold green") if self._active_machine else cmd2.stylize("null", "bold red")
        stylized_module_str = cmd2.stylize(self._active_module.filepath.name, "bold green") if self._active_module else cmd2.stylize("null", "bold red")
        machine_str = f"|mach:{stylized_machine_str}" if self.utilizes_state_machines else ""
        self.prompt = f"{self.repl_name}[conn:{stylized_connection_str}{machine_str}|mod:{stylized_module_str}]> "


def main() -> None:
    """Run the main entrypoint for the SMAL REPL."""
    repl = SMALREPL()
    repl.cmdloop()


if __name__ == "__main__":
    main()
