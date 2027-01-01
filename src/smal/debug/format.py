"""Wire constants and machine identity shared by generated C and host tools."""

import hashlib
import json
from collections import Counter
from dataclasses import fields, is_dataclass
from enum import IntEnum, StrEnum
from struct import Struct

from smal.core.ir import Expression, MachineIR

WORD = Struct("<Q")
ENVELOPE = Struct("<QQQ")
STEP_FIELDS = ("input", "source", "state", "result", "selected")
MAGIC = int.from_bytes(b"SMALDBG\0", "little")
VERSION = 1


class Level(StrEnum):
    """Increasing detail in each dispatch record."""

    OFF = "off"
    TRANSITIONS = "transitions"
    CONTEXT = "context"
    FULL = "full"

    @property
    def code(self) -> int:
        """Return the version-one wire tag."""
        return list(Level).index(self)


class Kind(IntEnum):
    """Record tags."""

    START = 1
    STEP = 2
    CHECKPOINT = 3
    END = 4


def fingerprint(machine: MachineIR) -> bytes:
    """Hash semantic fields and ID order, excluding paths, spans and warnings.

    Digest expression DAGs bottom-up to avoid expanding shared named guards.
    """
    memo = {}

    def encode(value):
        if isinstance(value, Expression):
            pending = [value]
            while pending:
                node = pending[-1]
                if id(node) in memo:
                    pending.pop()
                    continue
                children = [a for a in node.args if id(a) not in memo]
                if children:
                    pending.extend(children)
                    continue
                data = [node.kind, node.op, node.value, [memo[id(a)] for a in node.args]]
                memo[id(node)] = hashlib.sha256(json.dumps(data).encode()).hexdigest()
                pending.pop()
            return memo[id(value)]
        if is_dataclass(value):
            return {f.name: encode(getattr(value, f.name)) for f in fields(value) if f.compare}
        if isinstance(value, tuple):
            return [encode(v) for v in value]
        return value

    data = [
        encode(machine),
        sorted(machine.states),
        sorted(machine.events),
        sorted(a.name for a in machine.actions),
    ]
    return hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).digest()


def layout(machine: MachineIR, level: Level) -> dict:
    """Supply the encoder with protocol tags, digest and bounded frame capacity."""
    effects = max(sum(1 + len(call.args) for call in t.actions) for t in machine.transitions)
    groups = Counter((t.source, t.event) for t in machine.transitions)
    guards = max(groups.values())
    # Reserve space for the largest payload at the requested level.
    step_words = len(STEP_FIELDS)
    if level in (Level.CONTEXT, Level.FULL):
        step_words += 1 + 2 * len(machine.context)
    if level == Level.FULL:
        step_words += 4 + guards + effects
    start_words = 9 + len(machine.context)
    if (
        max(
            len(machine.transitions),
            len(machine.events),
            len(machine.states),
            len(machine.context),
            len(machine.actions),
        )
        >= 2**32
    ):
        raise ValueError("Capture ID space exhausted")
    return dict(
        kind=Kind,
        magic=MAGIC,
        version=VERSION,
        level=level.code,
        digest=[v for (v,) in WORD.iter_unpack(fingerprint(machine))],
        capacity=ENVELOPE.size + WORD.size * max(start_words, step_words),
        envelope=ENVELOPE.size,
        word=WORD.size,
        step_fields=STEP_FIELDS,
        guards=guards,
    )
