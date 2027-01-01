"""Terminal navigation and file-based device inspection."""

import json
import shlex
import sys
from dataclasses import asdict
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from smal.cli import display, traces
from smal.cli.arguments import MachineFile
from smal.cli.completion import completion
from smal.cli.loading import load_machine
from smal.debug.capture import decode
from smal.debug.compare import compare
from smal.debug.session import Session

HELP = (
    "send EVENT | explain | context | history | back | reset | step | continue | "
    "break EVENT_OR_STATE | watch FIELD | clear | save PATH | quit"
)


def _rows(rows):
    if not display.interactive(sys.stdout):
        for label, value, _ in rows:
            print(label, value)
        return
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold cyan", no_wrap=True)
    table.add_column()
    for label, value, style in rows:
        table.add_row(Text(label), Text(value, style=style))
    Console().print(table)


def _help():
    if not display.interactive(sys.stdout):
        print(HELP)
        return
    _rows(
        [
            ("Dispatch", "send EVENT   step   continue", ""),
            ("Inspect", "explain   context   history", ""),
            ("Navigate", "back   reset", ""),
            ("Stop after", "break EVENT_OR_STATE   watch FIELD   clear", ""),
            ("Session", "save PATH   help   quit", ""),
            ("Tab", "Complete commands, names and paths", "dim"),
        ]
    )


def _summary(session, number):
    obs = session.history[number - 1]
    result = obs.step.result if obs.step else "error"
    style = {"accepted": "bold green", "refused": "bold yellow", "error": "bold red"}[result]
    display.message(f"Step {number}   {obs.before.state} + {obs.event} → {result}", style)


def _explain(session, lines):
    if not session.history:
        print("At initial configuration")
        return
    _summary(session, len(session.history))
    obs = session.history[-1]
    rows = []
    values = dict(obs.before.context)
    for index, passed in obs.guards:
        guard = session.machine.transitions[index].guard
        start, end = guard.span.start, guard.span.end
        label = str(start)
        if start.line == end.line:
            label = lines[start.line - 1][start.column - 1 : end.column - 1]
        if guard.op == "literal":
            label = json.dumps(guard.value)
        # Show simple operands directly from the immutable input and IR literals.
        detail = ""
        if len(guard.args) == 2 and all(arg.op in ("literal", "read") for arg in guard.args):
            left, right = (
                values[arg.value] if arg.op == "read" else arg.value for arg in guard.args
            )
            detail = f" ({left} {guard.op} {right})"
        rows.append(
            (
                f"Guard #{index}",
                f"{label} → {str(passed).lower()}{detail} ({start})",
                "green" if passed else "yellow",
            )
        )
    if obs.error:
        rows.append(("Error", str(obs.error), "bold red"))
    else:
        rows.append(("State", obs.step.configuration.state, "bold"))
    changes = dict(obs.changes)
    for name, old in obs.before.context:
        detail = f"{old} → {changes[name]}" if name in changes else f"stayed at {old}"
        rows.append(("Context", f"{name} {detail}", "" if name in changes else "dim"))
    effects = traces.record(obs.step)["effects"] if obs.step else []
    if effects and display.interactive(sys.stdout):
        calls = [f"{name}({', '.join(map(json.dumps, args))})" for name, *args in effects]
        rows.append(("Effects", "\n".join(calls), "magenta"))
    else:
        rows.append(("Effects", json.dumps(effects) if effects else "none", "dim"))
    _rows(rows)


def _save(session, path, destination):
    if not session.history or any(o.error for o in session.history):
        raise ValueError("Replay requires a nonempty history of completed dispatches")
    traces.save(
        destination,
        path,
        "".join(json.dumps(traces.record(o.step)) + "\n" for o in session.history),
    )


def run(path: MachineFile, trace: Path | None = None, save_trace: Path | None = None) -> None:
    """Inspect a simulation, optionally stepping through a saved input path."""
    machine = load_machine(path)
    events = []
    if trace:
        saved = traces.read(trace)
        if isinstance(saved, traces.Counterexample):
            if saved.machine != machine.name:
                raise typer.BadParameter("Counterexample machine mismatch")
            events = saved.events
        else:
            events = [row.input for row in saved]
        traces.validate_events(machine, events)
    session = Session(machine, events)
    lines = path.read_text(encoding="utf-8").splitlines()
    with completion(machine):
        _repl(session, lines, path)
    if save_trace:
        try:
            _save(session, path, save_trace)
        except ValueError as error:
            raise typer.BadParameter(str(error)) from error


def _confirm(message):
    if sys.stdin.isatty():
        display.message(message, "cyan")


def _repl(session, lines, path):
    machine = session.machine
    if sys.stdin.isatty():
        _help()
    while True:
        try:
            command = shlex.split(input("debug> " if sys.stdin.isatty() else ""))
            match command:
                case []:
                    continue
                case ["quit" | "exit"]:
                    break
                case ["send", event]:
                    session.send(event)
                case ["step" | "continue" as mode]:
                    if len(session.history) == len(session.events):
                        print("End of recording")
                        continue
                    session.advance(continuous=mode == "continue")
                case ["back"]:
                    session.back()
                case ["reset"]:
                    session.reset()
                case ["explain"]:
                    pass
                case ["history"]:
                    for number in range(1, len(session.history) + 1):
                        _summary(session, number)
                    continue
                case ["context"]:
                    current = session.current
                    if display.interactive(sys.stdout):
                        rows = [("State", current.state, "bold")]
                        rows.extend((k, json.dumps(v), "") for k, v in current.context)
                        _rows(rows)
                    else:
                        print(current.state, json.dumps(dict(current.context)))
                    continue
                case ["break", name] if name in machine.states or name in machine.events:
                    session.breakpoints.add(name)
                    _confirm(f"Breakpoint set on {name}")
                    continue
                case ["watch", name] if name in dict(session.current.context):
                    session.watches.add(name)
                    _confirm(f"Watching {name}")
                    continue
                case ["clear"]:
                    session.breakpoints.clear()
                    session.watches.clear()
                    _confirm("Cleared breakpoints and watches")
                    continue
                case ["save", filename]:
                    _save(session, path, Path(filename).expanduser())
                    _confirm(f"Saved {filename}")
                    continue
                case _:
                    _help()
                    continue
            _explain(session, lines)
        except EOFError:
            break
        except (ValueError, RuntimeError) as error:
            display.error(str(error))


def _load(path, capture):
    machine = load_machine(path)
    try:
        return machine, decode(machine, capture.read_bytes())
    except (ValueError, OSError) as error:
        display.error(str(error))
        raise typer.Exit(2) from error


def inspect(path: MachineFile, capture: Path) -> None:
    """Decode a portable capture as JSON."""
    _, run = _load(path, capture)
    print(json.dumps(asdict(run)))


def check(path: MachineFile, capture: Path) -> None:
    """Compare a device recording with the reference interpreter."""
    machine, run = _load(path, capture)
    report = compare(machine, run)
    for line in report.details:
        print(line)
    print(report.status.upper())
    if report.status != "match":
        raise typer.Exit(1 if report.status == "divergence" else 3)
