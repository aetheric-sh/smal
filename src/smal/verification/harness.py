"""Standalone C probes and their line-oriented snapshot/observation protocol."""

from dataclasses import dataclass
from pathlib import Path

from smal.codegen.c import COptions, build_model
from smal.codegen.renderer import template_environment
from smal.core.interpreter import Configuration, RangeError, dispatch, initial_configuration
from smal.core.ir import Binding, MachineIR, Value
from smal.debug.capture import frame
from smal.debug.compare import reference
from smal.debug.format import Kind, Level


def render_probe(machine: MachineIR, directory: Path, options: COptions) -> Path:
    """Use the generated public API in a separate translation unit."""
    model = build_model(machine, options)
    template = template_environment("smal.codegen.c").get_template("verify.c.j2")
    content = template.render(
        model=model,
        n=model.names,
        actions=zip((a.name for a in machine.actions), model.actions, strict=True),
        signed={"int8_t", "int16_t", "int32_t", "int64_t"},
    )
    path = directory / "_verify.c"
    path.write_text(content, encoding="utf-8")
    return path


def _values(bindings: tuple[Binding, ...], values: tuple[Value, ...]) -> str:
    # C enums use the declared member order. Boolean values are 0 or 1.
    return "".join(
        f" {b.domain.members.index(v) if isinstance(v, str) else int(v)}"
        for b, v in zip(bindings, values, strict=True)
    )


@dataclass(frozen=True, slots=True)
class Vector:
    """One independent dispatch from a reachable configuration."""

    before: Configuration
    event: str
    request: str
    expected: str
    observation: dict | None = None


class Harness:
    """Encode inputs and independently predict the complete output of each probe."""

    def __init__(self, machine: MachineIR, level: Level = Level.OFF):
        """Use the same sorted state and event tables as the public name mapper."""
        self.level = level
        self.machine = machine
        self.states = {name: i for i, name in enumerate(sorted(machine.states))}
        self.events = {name: i for i, name in enumerate(sorted(machine.events))}
        self.params = {a.name: a.params for a in machine.actions}
        start = initial_configuration(machine)
        self.initial = start.state + self._context(start)

    def _context(self, configuration: Configuration) -> str:
        return _values(self.machine.context, tuple(v for _, v in configuration.context))

    def vector(self, before: Configuration, event: str) -> Vector:
        """Include refused inputs and check rollback on range errors."""
        context = self._context(before)
        request = f"{self.states[before.state]} {self.events[event]}{context}\n"
        observations = []
        try:
            step = dispatch(
                self.machine,
                before,
                event,
                observer=observations.append if self.level != Level.OFF else None,
            )
        except RangeError:
            expected = f"{before.state}{context} error range 0"
        else:
            after = step.configuration
            expected = f"{after.state}{self._context(after)} {step.result} none {len(step.effects)}"
            for effect in step.effects:
                expected += f" {effect.name}" + _values(self.params[effect.name], effect.args)
        return Vector(
            before,
            event,
            request,
            expected,
            reference(self.machine, observations[0], self.level) if observations else None,
        )

    def matches(self, vector: Vector, actual: str) -> bool:
        """Check the callback independently of the public dispatch result."""
        if vector.observation is not None:
            encoded, _, actual = actual.partition(" ")
            try:
                data = bytes.fromhex(encoded)
                kind, seq, reader, end = frame(data)
                if kind != Kind.STEP or seq or end != len(data):
                    return False
                if reader.step(self.machine, self.level) != vector.observation or reader.words:
                    return False
            except ValueError:
                return False
        return actual == vector.expected
