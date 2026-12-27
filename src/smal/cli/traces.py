"""Serialization and validation for CLI simulation traces and counterexamples."""

import json
from pathlib import Path
from typing import Literal

import typer
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, field_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from smal.cli import display
from smal.cli.output import write_output
from smal.core.interpreter import Step
from smal.core.ir import MachineIR, Value


class Observation(BaseModel):
    """One completed dispatch in the simulator's JSON Lines format."""

    model_config = ConfigDict(extra="forbid", strict=True)
    input: str
    result: Literal["accepted", "refused"]
    state: str
    context: dict[str, Value]
    effects: list[list[Value]]

    @field_validator("effects")
    @classmethod
    def named_effects(cls, effects: list[list[Value]]) -> list[list[Value]]:
        """Require an action name before the arguments."""
        if any(not effect or not isinstance(effect[0], str) for effect in effects):
            raise ValueError("Each effect must start with an action name")
        return effects


class Counterexample(BaseModel):
    """An input path to a failure, possibly before any event was dispatched."""

    model_config = ConfigDict(extra="forbid", strict=True)
    format: Literal["smal-counterexample-v1"]
    machine: str
    events: list[str]
    reason: str


def record(step: Step) -> dict:
    """Return the public JSON representation of a completed step."""
    return {
        "input": step.event,
        "result": step.result,
        "state": step.configuration.state,
        "context": dict(step.configuration.context),
        "effects": [[effect.name, *effect.args] for effect in step.effects],
    }


def validate_events(machine: MachineIR, events: list[str]) -> None:
    """Reject unknown inputs before emitting any observations."""
    for event in events:
        if event not in machine.events:
            display.error(f"Unknown event {event!r}. Expected one of {', '.join(machine.events)}")
            raise typer.Exit(2)


def save(path: Path, source: Path, content: str) -> None:
    """Write a complete artifact using the CLI's input and symlink protections."""
    try:
        write_output(path, source, content)
    except OSError as error:
        display.error(str(error))
        raise typer.Exit(2) from error


def read(path: Path) -> Counterexample | list[Observation]:
    """Load a counterexample or validate every simulation row before execution."""
    try:
        text = path.read_text(encoding="utf-8").strip()
        if path.suffix.lower() in {".yaml", ".yml"} and not text.startswith("{"):
            data = YAML(typ="safe", pure=True).load(text)
            rows = TypeAdapter(list[Observation]).validate_python(data)
        else:
            if text:
                first, _ = json.JSONDecoder().raw_decode(text)
                if isinstance(first, dict) and "format" in first:
                    return Counterexample.model_validate_json(text)
            rows = []
            for number, line in enumerate(text.splitlines(), 1):
                try:
                    rows.append(Observation.model_validate_json(line))
                except ValidationError as error:
                    raise ValueError(f"line {number}: {error}") from error
        if not rows:
            raise ValueError("empty trace")
        return rows
    except (OSError, ValueError, RecursionError, YAMLError) as error:
        display.error(f"{path}: {error}")
        raise typer.Exit(2) from error
