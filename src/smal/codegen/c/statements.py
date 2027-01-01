"""Emit guarded C11 transition blocks with one commit point."""

from dataclasses import dataclass
from textwrap import indent

from smal.codegen.c.expressions import emit_expression, emit_literal
from smal.codegen.c.identifiers import CallbackNames, CIdentifiers
from smal.codegen.c.types import CTypes, ExpressionType, TransitionTypes
from smal.core.ir import Binding, Call, Expression, MachineIR, Transition


class _Emitter:
    def __init__(
        self,
        machine: MachineIR,
        names: CIdentifiers,
        types: CTypes,
        *,
        callbacks: bool = False,
        trace: int = 0,
    ) -> None:
        """Reuse the declaration lookups across every transition."""
        self.trace = trace
        self.names = names
        self.types = types
        self.variables = {binding.name: binding for binding in machine.context}
        self.actions = {action.name: action for action in machine.actions}
        self.step_type = names.types["step"]
        self.next = "next->context" if callbacks else "next.context"
        self.site = "++*site;" if callbacks else "++log->site;"
        self.range_error = (
            "return false;"
            if callbacks
            else (
                f"return ({self.step_type}){{ .result = {names.symbols['ERROR']}, "
                f".error = {names.symbols['ERROR_RANGE']} }};"
            )
        )

    def assignment(
        self,
        target: str,
        storage: str,
        binding: Binding,
        expression: Expression,
        plan: ExpressionType,
        context: str,
    ) -> list[str]:
        """Check in the expression's type before narrowing to destination storage."""
        value = emit_expression(expression, plan, self.names, context=context)
        domain = binding.domain
        if domain.kind != "int":
            return [f"{target} = {value};"]

        lo, hi = plan.limits
        if hi < domain.minimum or lo > domain.maximum:
            # An unreachable guard can make a disjoint assignment valid in the IR.
            return [self.range_error]
        checks = []
        if lo < domain.minimum:
            checks.append(f"value < {emit_literal(domain.minimum, plan.result, self.names)}")
        if hi > domain.maximum:
            checks.append(f"value > {emit_literal(domain.maximum, plan.result, self.names)}")
        if not checks:
            return [f"{target} = ({storage}){value};"]

        # Scope each temporary separately so every RHS is evaluated exactly once.
        return [
            "{",
            f"    const {plan.result} value = {value};",
            f"    if ({' || '.join(checks)}) {{",
            f"        {self.range_error}",
            "    }",
            f"    {target} = ({storage})value;",
            "}",
        ]

    def updates(self, transition: Transition, plan: TransitionTypes) -> list[str]:
        names = self.names
        lines = []
        for name, expression in transition.updates:
            if self.trace == 3:
                lines.append(self.site)
            lines.extend(
                self.assignment(
                    f"{self.next}.{names.context_fields[name]}",
                    self.types.context[name],
                    self.variables[name],
                    expression,
                    plan.updates[name],
                    "machine->context",
                )
            )

        return lines

    def effect(
        self, call: Call, arguments: tuple[ExpressionType, ...], destination: str
    ) -> list[str]:
        """Stage one action and its checked arguments in the supplied effect slot."""
        names = self.names
        lines = [f"{destination}action = {names.actions[call.name]};"]
        args = f"{destination}args.{names.action_fields[call.name]}"
        params = self.actions[call.name].params
        for param, expr, plan in zip(params, call.args, arguments, strict=True):
            if self.trace == 3:
                lines.append(self.site)
            lines.extend(
                self.assignment(
                    f"{args}.{names.parameters[call.name][param.name]}",
                    self.types.parameters[call.name][param.name],
                    param,
                    expr,
                    plan,
                    self.next,
                )
            )
        return lines

    def effects(self, transition: Transition, plan: TransitionTypes) -> list[str]:
        """Inline action calls for switch and matrix dispatch."""
        lines = []
        for i, call in enumerate(transition.actions):
            lines.extend(self.effect(call, plan.arguments[i], f"step.effects[{i}]."))
        if transition.actions:
            lines.append(f"step.effect_count = {len(transition.actions)}u;")
        return lines

    def transition(self, transition: Transition, plan: TransitionTypes, index: int) -> str:
        names = self.names
        guard = emit_expression(transition.guard, plan.guard, names)
        if self.trace:
            guard = f"{names.prefix}_observe(log, {index}u, {guard})"
        lines = [
            f"{names.machine_type} next = *machine;",
            f"next.state = {names.states[transition.target]};",
            *self.updates(transition, plan),
            f"{self.step_type} step = {{ .result = {names.symbols['ACCEPTED']} }};",
            *self.effects(transition, plan),
            "*machine = next;",
            "return step;",
        ]
        return f"if ({guard}) {{\n" + indent("\n".join(lines), "    ") + "\n}"


def emit_statements(
    machine: MachineIR, names: CIdentifiers, types: CTypes, *, trace: int = 0
) -> tuple[str, ...]:
    """Return one guarded block per IR transition in canonical order.

    The enclosing dispatcher selects the state and event and returns refusal
    only after all matching blocks fall through.
    """
    emitter = _Emitter(machine, names, types, trace=trace)
    return tuple(
        emitter.transition(transition, plan, index)
        for index, (transition, plan) in enumerate(
            zip(machine.transitions, types.transitions, strict=True)
        )
    )


@dataclass(frozen=True, slots=True)
class CRow:
    """One transition with optional callbacks represented by C null pointers."""

    source: str
    event: str
    guard: str
    target: str
    update: str
    effects: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CTable:
    """Ordered rows, shared callback bodies and ordered arrays of callback names."""

    rows: tuple[CRow, ...]
    guards: tuple[tuple[str, str], ...]
    updates: tuple[tuple[str, str], ...]
    effects: tuple[tuple[str, str], ...]


def emit_table(
    machine: MachineIR, names: CIdentifiers, types: CTypes, *, full: bool = False
) -> CTable:
    """Intern callbacks by emitted body so only identical typed operations are shared."""
    emitter = _Emitter(machine, names, types, callbacks=True, trace=3 if full else 0)
    callbacks = CallbackNames(names)
    guards: dict[str, str] = {}
    updates: dict[str, str] = {}
    effects: dict[str, str] = {}
    rows = []

    def callback(pool: dict[str, str], role: str, hint: str, body: str) -> str:
        if not body:
            return "NULL"
        if body not in pool:
            pool[body] = callbacks.claim(role, hint)
        return pool[body]

    for t, plan in zip(machine.transitions, types.transitions, strict=True):
        guard = emit_expression(t.guard, plan.guard, names)
        chain = tuple(
            callback(
                effects, "effects", call.name, "\n".join(emitter.effect(call, args, "effect->"))
            )
            for call, args in zip(t.actions, plan.arguments, strict=True)
        )
        rows.append(
            CRow(
                names.states[t.source],
                names.events[t.event],
                callback(guards, "guard", t.event, guard if guard != "true" else ""),
                names.states[t.target],
                callback(updates, "update", t.event, "\n".join(emitter.updates(t, plan))),
                chain,
            )
        )
    return CTable(
        tuple(rows),
        tuple((name, body) for body, name in guards.items()),
        tuple((name, body) for body, name in updates.items()),
        tuple((name, body) for body, name in effects.items()),
    )
