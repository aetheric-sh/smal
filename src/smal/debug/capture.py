"""Strict decoding of portable device recordings."""

from collections import deque
from dataclasses import dataclass

from smal.core.interpreter import Configuration
from smal.core.ir import Binding, MachineIR, Value
from smal.debug.format import ENVELOPE, MAGIC, STEP_FIELDS, VERSION, WORD, Kind, Level, fingerprint


@dataclass(frozen=True)
class Record:
    """A sequenced observation or recovery snapshot."""

    sequence: int
    kind: Kind
    data: dict | Configuration | None


@dataclass(frozen=True)
class Capture:
    """Validated metadata and frames. An absent end marker indicates possible loss."""

    fingerprint: str
    level: Level
    ticks_per_second: int
    start: Configuration
    records: tuple[Record, ...]


class _Reader:
    def __init__(self, data: bytes):
        if len(data) % WORD.size:
            raise ValueError("Truncated capture")
        self.words = deque(v for (v,) in WORD.iter_unpack(data))

    def take(self):
        if not self.words:
            raise ValueError("Truncated record")
        return self.words.popleft()

    def lookup(self, items):
        index = self.take()
        if index >= len(items):
            raise ValueError(f"Unknown ID {index}")
        return items[index]

    def value(self, binding: Binding) -> Value:
        domain = binding.domain
        if domain.members:
            return self.lookup(domain.members)
        if domain.kind == "bool":
            return self.lookup((False, True))
        value = self.take()
        if domain.minimum < 0 and value >= 2**63:
            value -= 2**64
        if not domain.minimum <= value <= domain.maximum:
            raise ValueError(f"Invalid {binding.name} value {value}")
        return value

    def snapshot(self, machine):
        return Configuration(
            self.lookup(sorted(machine.states)),
            tuple((b.name, self.value(b)) for b in machine.context),
        )

    def step(self, machine, level):
        states = sorted(machine.states)
        data = dict(zip(STEP_FIELDS, (self.take() for _ in STEP_FIELDS), strict=True))
        for field, values in (
            ("input", sorted(machine.events)),
            ("source", states),
            ("state", states),
            ("result", ("accepted", "refused", "error")),
        ):
            if data[field] >= len(values):
                raise ValueError(f"Unknown {field} ID {data[field]}")
            data[field] = values[data[field]]
        selected = data["selected"]
        if selected > len(machine.transitions):
            raise ValueError("Unknown transition ID")
        data["selected"] = selected - 1 if selected else None
        if level.code >= 2:
            changes = {}
            for _ in range(self.take()):
                field = self.lookup(machine.context)
                if field.name in changes:
                    raise ValueError("Duplicate context change")
                changes[field.name] = self.value(field)
            data["changes"] = changes
        if level == Level.FULL:
            data["error"] = self.lookup(
                ("none", "null_machine", "invalid_configuration", "unknown_event", "range")
            )
            site = self.take()
            if site and (not selected or site > len(sites(machine.transitions[selected - 1]))):
                raise ValueError("Unknown expression ID")
            data["site"] = site
            guards = []
            for _ in range(self.take()):
                index, passed = divmod(self.take(), 2)
                if index >= len(machine.transitions):
                    raise ValueError("Unknown guard ID")
                guards.append((index, bool(passed)))
            data["guards"] = guards
            effects = []
            actions = sorted(machine.actions, key=lambda a: a.name)
            for _ in range(self.take()):
                action = self.lookup(actions)
                effects.append([action.name, *(self.value(p) for p in action.params)])
            data["effects"] = effects
        return data


def sites(transition):
    """Index checked expressions in execution order, including non-integer fields."""
    return [expr for _, expr in transition.updates] + [
        expr for call in transition.actions for expr in call.args
    ]


def frame(data: bytes, offset: int = 0):
    """Split a bounded frame without allowing reads into its successor."""
    if len(data) - offset < ENVELOPE.size:
        raise ValueError("Truncated frame header")
    size, kind, sequence = ENVELOPE.unpack_from(data, offset)
    if size < ENVELOPE.size or offset + size > len(data):
        raise ValueError("Truncated or invalid record length")
    reader = _Reader(data[offset + ENVELOPE.size : offset + size])
    return Kind(kind), sequence, reader, offset + size


def decode(machine: MachineIR, data: bytes) -> Capture:
    """Check compatibility before looking up any IDs."""
    kind, sequence, r, offset = frame(data)
    if kind != Kind.START or sequence or r.take() != MAGIC:
        raise ValueError("Invalid capture header")
    if r.take() != VERSION:
        raise ValueError("Unsupported capture version")
    level = r.lookup(list(Level))
    if level == Level.OFF:
        raise ValueError("Invalid trace level")
    digest = b"".join(WORD.pack(r.take()) for _ in range(4))
    if digest != fingerprint(machine):
        raise ValueError("Machine fingerprint mismatch")
    ticks = r.take()
    start = r.snapshot(machine)
    if r.words:
        raise ValueError("Unexpected header fields")
    records = []
    while offset < len(data):
        kind, number, r, offset = frame(data, offset)
        if number <= sequence or kind == Kind.START:
            raise ValueError("Invalid record sequence")
        sequence = number
        if kind == Kind.STEP:
            payload = r.step(machine, level)
        elif kind == Kind.CHECKPOINT:
            payload = r.snapshot(machine)
        else:
            if offset != len(data):
                raise ValueError("Trailing data after end")
            payload = None
        if r.words:
            raise ValueError("Unexpected record fields")
        records.append(Record(number, kind, payload))
    return Capture(digest.hex(), level, ticks, start, tuple(records))
