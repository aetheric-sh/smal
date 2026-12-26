"""Render SMAL declarations as Mermaid state diagrams."""

import re

from smal.core.ast.machine import Machine, Transition
from smal.core.ast.types import Expression


def _expression(value: Expression) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    # Keep each edge on one line and avoid HTML-like text in compact comparisons.
    return re.sub(r"\s*([<>]=?)\s*", r" \1 ", " ".join(str(value).split()))


def _label(transition: Transition) -> str:
    label = transition.on
    if "guard" in transition.model_fields_set:
        label += f" [{_expression(transition.guard)}]"
    operations = [f"{name} = {_expression(value)}" for name, value in transition.update.items()]
    for action in transition.actions:
        args = ", ".join(_expression(value) for value in action.args)
        operations.append(f"{action.call}({args})")
    if operations:
        label += " / " + ", ".join(operations)
    return label


def render_mermaid(machine: Machine) -> str:
    """Return Mermaid source for a validated machine, preserving authored guard names."""
    # Explicit aliases keep user names such as 'end' out of Mermaid's grammar.
    ids = {name: f"S{i}" for i, name in enumerate(machine.states)}
    lines = ["stateDiagram-v2", f"    %% {machine.machine}"]
    for name, alias in ids.items():
        lines.append(f'    state "{name}" as {alias}')
    lines.append(f"    [*] --> {ids[machine.initial]}")
    for name, state in machine.states.items():
        for transition in state.transitions:
            target = ids[transition.target or name]
            lines.append(f"    {ids[name]} --> {target} : {_label(transition)}")
    for final in machine.final:
        lines.append(f"    {ids[final]} --> [*]")
    return "\n".join(lines) + "\n"
