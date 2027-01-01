"""Immutable declarations and dispatch layouts for rendering one C11 machine."""

from collections import defaultdict
from dataclasses import dataclass

from smal.codegen.c.expressions import emit_literal
from smal.codegen.c.identifiers import CIdentifiers, map_identifiers
from smal.codegen.c.options import COptions, DispatchStrategy
from smal.codegen.c.statements import CTable, emit_statements, emit_table
from smal.codegen.c.types import integer_type, map_types
from smal.core.ir import Domain, MachineIR
from smal.core.semantics.resolution import representation


@dataclass(frozen=True, slots=True)
class CEnum:
    """A typedef and its enumerators in numeric order."""

    name: str
    members: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CConstant:
    """A constant with its intended storage type and C literal."""

    name: str
    type: str
    literal: str


@dataclass(frozen=True, slots=True)
class CField:
    """A context field or positional action parameter."""

    name: str
    type: str
    initial: str | None = None


@dataclass(frozen=True, slots=True)
class CAction:
    """An action tag and the corresponding effect union member."""

    tag: str
    field: str
    payload_type: str | None
    parameters: tuple[CField, ...]


@dataclass(frozen=True, slots=True)
class CCase:
    """An event case with guarded blocks in execution order."""

    event: str
    handler: str
    blocks: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CState:
    """A state dispatch entry. Final states require no handler."""

    name: str
    handler: str | None
    cases: tuple[CCase, ...]


@dataclass(frozen=True, slots=True)
class CModel:
    """Template inputs with all identifiers, literal spellings and types resolved."""

    names: CIdentifiers
    enums: tuple[CEnum, ...]
    constants: tuple[CConstant, ...]
    context: tuple[CField, ...]
    context_checks: tuple[str, ...]
    initial_state: str
    states: tuple[CState, ...]
    table: CTable | None
    actions: tuple[CAction, ...]
    max_effects: int
    effect_count_type: str
    trace: int

    @property
    def payloads(self) -> tuple[CAction, ...]:
        """Return only actions needing storage in the effect argument union."""
        return tuple(action for action in self.actions if action.parameters)


def _checks(domain: Domain, field: CField, names: CIdentifiers) -> tuple[str, ...]:
    """Validate caller-owned context before relying on the planner's bounds."""
    value = f"machine->context.{field.name}"
    if domain.members:
        choices = [f"{value} == {names.enum_members[m]}" for m in domain.members]
        return ("(" + " || ".join(choices) + ")",)
    if domain.kind == "bool":
        return ()
    lo, hi = representation(field.type.removesuffix("_t"))
    checks = []
    if domain.minimum > lo:
        checks.append(f"{value} >= {emit_literal(domain.minimum, field.type, names)}")
    if domain.maximum < hi:
        checks.append(f"{value} <= {emit_literal(domain.maximum, field.type, names)}")
    return tuple(checks)


def _states(machine: MachineIR, names: CIdentifiers, blocks: tuple[str, ...]) -> tuple[CState, ...]:
    groups = defaultdict(lambda: defaultdict(list))
    for transition, block in zip(machine.transitions, blocks, strict=True):
        groups[transition.source][transition.event].append(block)
    return tuple(
        CState(
            names.states[state],
            None if state in machine.final else names.state_handlers[state],
            tuple(
                CCase(names.events[event], f"{names.state_handlers[state]}_case_{i}", tuple(body))
                for i, (event, body) in enumerate(groups[state].items())
            ),
        )
        for state in machine.states
    )


def build_model(machine: MachineIR, options: COptions | None = None) -> CModel:
    """Lower validated IR into a deterministic C model without rendering or file I/O."""
    options = options or COptions()
    names = map_identifiers(machine, options)
    types = map_types(machine, names)
    trace = options.trace.code
    blocks = emit_statements(machine, names, types, trace=trace)
    enums = [
        CEnum(names.types["state"], tuple(names.states.values())),
        CEnum(names.types["event"], tuple(names.events.values())),
        CEnum(
            names.types["result"], tuple(names.symbols[k] for k in ("ACCEPTED", "REFUSED", "ERROR"))
        ),
        CEnum(
            names.types["error"],
            tuple(v for k, v in names.symbols.items() if k.startswith("ERROR_")),
        ),
    ]
    if machine.actions:
        enums.append(CEnum(names.types["action"], tuple(names.actions.values())))
    fields = []
    checks = []
    for binding in machine.context:
        name = binding.name
        domain = binding.domain
        if domain.members:
            enums.append(
                CEnum(names.enum_types[name], tuple(names.enum_members[m] for m in domain.members))
            )
        storage = types.context[name]
        field = CField(
            names.context_fields[name], storage, emit_literal(binding.initial, storage, names)
        )
        fields.append(field)
        checks.extend(_checks(domain, field, names))

    constants = tuple(
        CConstant(
            names.constants[b.name],
            types.constants[b.name],
            emit_literal(b.initial, types.constants[b.name], names),
        )
        for b in machine.constants
    )
    actions = tuple(
        CAction(
            names.actions[action.name],
            names.action_fields[action.name],
            names.payload_types.get(action.name),
            tuple(
                CField(
                    names.parameters[action.name][param.name],
                    types.parameters[action.name][param.name],
                )
                for param in action.params
            ),
        )
        for action in machine.actions
    )
    # The initial state has at least one outgoing transition in validated IR.
    largest = max(machine.transitions, key=lambda transition: len(transition.actions))
    capacity = len(largest.actions)
    return CModel(
        names=names,
        enums=tuple(enums),
        constants=constants,
        context=tuple(fields),
        context_checks=tuple(checks),
        initial_state=names.states[machine.initial],
        states=_states(machine, names, blocks),
        trace=trace,
        table=emit_table(machine, names, types, full=trace == 3)
        if options.dispatch == DispatchStrategy.TABLE
        else None,
        actions=actions,
        max_effects=capacity,
        effect_count_type=integer_type((0, capacity), largest.span),
    )
