"""Deterministic C11 identifiers for a validated SMAL machine."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from pydantic.alias_generators import to_snake

from smal.codegen.c.options import COptions
from smal.core.ir import MachineIR

# Leading underscores are removed before allocation, including those of C11's
# underscore-prefixed keywords. stdbool.h defines three additional macros.
_RESERVED = frozenset(
    """
    auto break case char const continue default do double else enum extern float
    for goto if inline int long register restrict return short signed sizeof static
    struct switch typedef union unsigned void volatile while bool true false NULL
    offsetof size_t ptrdiff_t wchar_t max_align_t
""".split()
)
# Integer typedefs, limits and constant macros provided by stdint.h.
_STDINT = re.compile(
    r"(?:(?:U?INT(?:_FAST|_LEAST)?[0-9]+|U?INT(?:MAX|PTR)|PTRDIFF|SIG_ATOMIC|SIZE|WCHAR|WINT)"
    r"_(?:MIN|MAX)|U?INT(?:[0-9]+|MAX)_C|u?int(?:(?:_fast|_least)?[0-9]+|max|ptr)_t)"
)
_TYPES = ("state", "event", "context", "result", "error", "action", "effect", "step")
_SYMBOLS = (
    "MAX_EFFECTS",
    "ACCEPTED",
    "REFUSED",
    "ERROR",
    "ERROR_NONE",
    "ERROR_NULL_MACHINE",
    "ERROR_INVALID_CONFIGURATION",
    "ERROR_UNKNOWN_EVENT",
    "ERROR_RANGE",
)

Names = Mapping[str, str]


def _stem(name: str) -> str:
    """Normalize SMAL names without introducing reserved or numeric prefixes."""
    stem = to_snake(name).strip("_")
    if not stem:
        return "smal"
    return f"smal_{stem}" if stem[0].isdigit() else stem


class _Scope:
    """Allocate distinct names within one C identifier namespace."""

    def __init__(self) -> None:
        """Start with an empty set of generated identifiers."""
        self.used: set[str] = set()

    def claim(self, base: str) -> str:
        candidate = base
        index = 2
        while candidate in self.used or candidate in _RESERVED or _STDINT.fullmatch(candidate):
            candidate = f"{base}_{index}"
            index += 1
        self.used.add(candidate)
        return candidate

    def names(self, names: Iterable[str], prefix: str = "", *, upper: bool = False) -> Names:
        mapped = {}
        for name in sorted(names):
            stem = _stem(name)
            mapped[name] = self.claim(prefix + (stem.upper() if upper else stem))
        return MappingProxyType(mapped)


@dataclass(frozen=True, slots=True)
class CIdentifiers:
    """Read-only name tables keyed by original IR names, scoped to one machine."""

    file_stem: str
    prefix: str
    header_guard: str
    machine_type: str
    types: Names
    functions: Names
    symbols: Names
    state_handlers: Names
    states: Names
    events: Names
    actions: Names
    constants: Names
    enum_types: Names
    enum_members: Names
    context_fields: Names
    action_fields: Names
    parameters: Mapping[str, Names]


def map_identifiers(machine: MachineIR, options: COptions | None = None) -> CIdentifiers:
    """Allocate public API names before user symbols, independently of mapping order."""
    stem = _stem(machine.name)
    prefix = options.prefix if options and options.prefix else stem
    upper = prefix.upper() + "_"
    public = _Scope()
    guard = public.claim(f"SMAL_{upper}H")
    machine_type = public.claim(f"{prefix}_t")
    types = {key: public.claim(f"{prefix}_{key}_t") for key in _TYPES}
    functions = {key: public.claim(f"{prefix}_{key}") for key in ("init", "dispatch")}
    symbols = {key: public.claim(upper + key) for key in _SYMBOLS}
    enums = sorted((b for b in machine.context if b.domain.members), key=lambda b: b.name)
    enum_types = {b.name: public.claim(f"{prefix}_{_stem(b.name)}_t") for b in enums}
    actions = [a.name for a in machine.actions]
    states = public.names(machine.states, upper + "STATE_", upper=True)
    events = public.names(machine.events, upper + "EVENT_", upper=True)
    action_ids = public.names(actions, upper + "ACTION_", upper=True)
    members = {}
    for binding in enums:
        enum_prefix = upper + _stem(binding.name).upper() + "_"
        members.update(public.names(binding.domain.members, enum_prefix, upper=True))
    constants = public.names((b.name for b in machine.constants), upper, upper=True)

    return CIdentifiers(
        file_stem=stem,
        prefix=prefix,
        header_guard=guard,
        machine_type=machine_type,
        types=MappingProxyType(types),
        functions=MappingProxyType(functions),
        symbols=MappingProxyType(symbols),
        state_handlers=public.names(machine.states, f"{prefix}_dispatch_"),
        states=states,
        events=events,
        actions=action_ids,
        constants=constants,
        enum_types=MappingProxyType(enum_types),
        enum_members=MappingProxyType(members),
        context_fields=_Scope().names(b.name for b in machine.context),
        action_fields=_Scope().names(actions),
        parameters=MappingProxyType(
            {
                action.name: _Scope().names(p.name for p in action.params)
                for action in machine.actions
            }
        ),
    )
