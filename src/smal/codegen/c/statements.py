"""Emit guarded C11 transition blocks with one commit point."""

from textwrap import indent

from smal.codegen.c.expressions import emit_expression, emit_literal
from smal.codegen.c.identifiers import CIdentifiers
from smal.codegen.c.types import CTypes, ExpressionType, TransitionTypes
from smal.core.ir import Binding, Expression, MachineIR, Transition


class _Emitter:
    def __init__(self, machine: MachineIR, names: CIdentifiers, types: CTypes) -> None:
        """Reuse the declaration lookups across every transition."""
        self.names = names
        self.types = types
        self.variables = {binding.name: binding for binding in machine.context}
        self.actions = {action.name: action for action in machine.actions}
        self.step_type = names.types["step"]
        self.range_error = (
            f"return ({self.step_type}){{ .result = {names.symbols['ERROR']}, "
            f".error = {names.symbols['ERROR_RANGE']} }};"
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

    def transition(self, transition: Transition, plan: TransitionTypes) -> str:
        names = self.names
        guard = emit_expression(transition.guard, plan.guard, names)
        lines = [
            f"{names.machine_type} next = *machine;",
            f"next.state = {names.states[transition.target]};",
        ]
        for name, expression in transition.updates:
            lines.extend(
                self.assignment(
                    f"next.context.{names.context_fields[name]}",
                    self.types.context[name],
                    self.variables[name],
                    expression,
                    plan.updates[name],
                    "machine->context",
                )
            )

        lines.append(f"{self.step_type} step = {{ .result = {names.symbols['ACCEPTED']} }};")
        for i, call in enumerate(transition.actions):
            effect = f"step.effects[{i}]"
            lines.append(f"{effect}.action = {names.actions[call.name]};")
            args = f"{effect}.args.{names.action_fields[call.name]}"
            params = self.actions[call.name].params
            for param, expr, arg_plan in zip(params, call.args, plan.arguments[i], strict=True):
                lines.extend(
                    self.assignment(
                        f"{args}.{names.parameters[call.name][param.name]}",
                        self.types.parameters[call.name][param.name],
                        param,
                        expr,
                        arg_plan,
                        "next.context",
                    )
                )
        if transition.actions:
            lines.append(f"step.effect_count = {len(transition.actions)}u;")
        lines.extend(["*machine = next;", "return step;"])
        return f"if ({guard}) {{\n" + indent("\n".join(lines), "    ") + "\n}"


def emit_statements(machine: MachineIR, names: CIdentifiers, types: CTypes) -> tuple[str, ...]:
    """Return one guarded block per IR transition in canonical order.

    The enclosing dispatcher selects the state and event and returns refusal
    only after all matching blocks fall through.
    """
    emitter = _Emitter(machine, names, types)
    return tuple(
        emitter.transition(transition, plan)
        for transition, plan in zip(machine.transitions, types.transitions, strict=True)
    )
