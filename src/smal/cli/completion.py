"""Readline completion for the simulation debugger."""

import os
import shlex
import sys
from contextlib import contextmanager
from pathlib import Path

from smal.core.ir import MachineIR

COMMANDS = (
    "send",
    "explain",
    "context",
    "history",
    "back",
    "reset",
    "step",
    "continue",
    "break",
    "watch",
    "clear",
    "save",
    "help",
    "quit",
    "exit",
)


def _paths(argument: str) -> list[str]:
    # Complete the shell token, including an unfinished quote or escaped spaces.
    quote = argument[:1] if argument.startswith(("'", '"')) else ""
    try:
        tokens = shlex.split(argument + quote)
        if len(tokens) > 1:
            return []
        prefix = tokens[0] if tokens else ""
        directory, name = os.path.split(prefix)
        base = Path(directory or ".").expanduser()
        matches = []
        for entry in base.iterdir():
            if not entry.name.startswith(name) or (
                entry.name.startswith(".") and not name.startswith(".")
            ):
                continue
            path = prefix[: len(prefix) - len(name)] + entry.name
            if entry.is_dir():
                path += os.sep
            if quote:
                escaped = (
                    path.replace("'", "'\\''")
                    if quote == "'"
                    else path.replace("\\", "\\\\").replace('"', '\\"')
                )
                matches.append(quote + escaped + ("" if path.endswith(os.sep) else quote))
            else:
                matches.append("".join("\\" + c if c in " \\|\"'\t" else c for c in path))
        return sorted(matches)
    except (ValueError, RuntimeError, OSError):
        return []


def candidates(machine: MachineIR, line: str) -> list[str]:
    """Return matching command lines up to the cursor."""
    stripped = line.lstrip()
    parts = stripped.split(maxsplit=1)
    command = parts[0] if parts else ""
    if stripped == command:
        return [line + name[len(command) :] for name in COMMANDS if name.startswith(command)]
    arg = parts[1] if len(parts) > 1 else ""
    start = line[: len(line) - len(arg)]
    if command == "save":
        return [start + path for path in _paths(arg)]
    choices = {
        "send": machine.events,
        "break": (*machine.events, *machine.states),
        "watch": tuple(b.name for b in machine.context),
    }
    return [start + name for name in sorted(set(choices.get(command, ()))) if name.startswith(arg)]


@contextmanager
def completion(machine: MachineIR):
    """Install a session-local completer where Python provides readline."""
    if not sys.stdin.isatty():
        yield
        return
    try:
        import readline
    except ImportError:
        yield
        return

    matches = []

    def complete(text, state):
        if state == 0:
            line = readline.get_line_buffer()[: readline.get_endidx()]
            start = readline.get_begidx()
            matches[:] = [
                item[start:] for item in candidates(machine, line) if item.startswith(line[:start])
            ]
        return matches[state] if state < len(matches) else None

    previous = readline.get_completer()
    delimiters = readline.get_completer_delims()
    try:
        readline.set_completer_delims(" \t")
        readline.set_completer(complete)
        libedit = getattr(readline, "backend", None) == "editline" or "libedit" in (
            readline.__doc__ or ""
        )
        readline.parse_and_bind("bind ^I rl_complete" if libedit else "tab: complete")
        yield
    finally:
        readline.set_completer(previous)
        readline.set_completer_delims(delimiters)
