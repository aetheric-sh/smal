"""Plan C11 storage and evaluation types before emitting any C expressions."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from smal.codegen.c.identifiers import CIdentifiers, map_identifiers
from smal.core.diagnostics import Diagnostic, Severity, SourceSpan
from smal.core.ir import Binding, Expression, MachineIR, Transition
from smal.core.semantics.ranges import Box, Interval, bounds, interval, operation_interval
from smal.core.semantics.resolution import representation


class CTypeError(ValueError):
    """A value or operation cannot be represented by the target integer types."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        """Retain the source location for reporting by the backend."""
        self.diagnostic = diagnostic
        super().__init__(str(diagnostic))


def integer_type(limits: Interval, span: SourceSpan, *, arithmetic: bool = False) -> str:
    """Select a lossless fixed-width C type for a value or operation."""
    lo, hi = limits
    prefix = "int" if lo < 0 else "uint"
    # Avoid narrow operand types subject to promotion to signed int during arithmetic.
    for width in (32, 64) if arithmetic else (8, 16, 32, 64):
        name = f"{prefix}{width}"
        minimum, maximum = representation(name)
        if minimum <= lo and hi <= maximum:
            return f"{name}_t"
    role = "operation" if arithmetic else "value"
    raise CTypeError(
        Diagnostic(
            "SMAL3001",
            Severity.ERROR,
            f"No C11 integer type up to 64 bits covers {role} range {lo}..{hi}",
            span,
        )
    )


def storage_type(binding: Binding, names: CIdentifiers) -> str:
    """Map a variable, constant or parameter, respecting explicit representations."""
    domain = binding.domain
    if domain.kind == "bool":
        return "bool"
    if domain.members:
        return names.enum_types[domain.kind.removeprefix("enum:")]
    if domain.representation != "int":
        return f"{domain.representation}_t"
    return integer_type(bounds(domain), binding.span)


@dataclass(frozen=True, slots=True)
class ExpressionType:
    """Result type, range and required operand casts for a single expression tree."""

    result: str
    limits: Interval
    operand_type: str | None = None
    args: tuple["ExpressionType", ...] = ()
    folded: int | None = None


@dataclass(frozen=True, slots=True)
class TransitionTypes:
    """Type plans in IR order for the guard, simultaneous updates and ordered calls."""

    guard: ExpressionType
    updates: Mapping[str, ExpressionType]
    arguments: tuple[tuple[ExpressionType, ...], ...]


@dataclass(frozen=True, slots=True)
class CTypes:
    """C declarations and expression plans keyed by IR names or transition index."""

    context: Mapping[str, str]
    constants: Mapping[str, str]
    parameters: Mapping[str, Mapping[str, str]]
    transitions: tuple[TransitionTypes, ...]


def _narrow(box: Box, predicate: Expression, truth: bool = True) -> Box:
    """Conservatively narrow simple integer tests on the path being evaluated."""
    pending = [(predicate, truth)]
    seen = set()
    while pending:
        node, required = pending.pop()
        key = (id(node), required)
        if key in seen:
            continue
        seen.add(key)
        if node.op == "not":
            pending.append((node.args[0], not required))
        elif (node.op == "and" and required) or (node.op == "or" and not required):
            pending.extend((child, required) for child in node.args)
        else:
            box = _comparison_bounds(box, node, required)
    return box


def _comparison_bounds(box: Box, predicate: Expression, truth: bool) -> Box:
    op = predicate.op
    if op not in ("<", "<=", ">", ">=", "==", "!="):
        return box
    left, right = predicate.args
    if left.op != "read":
        left, right = right, left
        op = op.translate(str.maketrans("<>", "><"))
    if left.op != "read" or left.kind != "int":
        return box
    if not truth:
        op = {"<": ">=", "<=": ">", ">": "<=", ">=": "<", "==": "!=", "!=": "=="}[op]
    lo, hi = box[left.value]
    # Integer expressions contain only integer leaves. Narrow only when the
    # other operand has a single proven value, including folded bounds.
    n, upper = interval(right, box, {})
    if n != upper:
        return box
    if op == "!=":
        lo += int(lo == n)
        hi -= int(hi == n)
    else:
        if op in (">", ">=", "=="):
            lo = max(lo, n + (op == ">"))
        if op in ("<", "<=", "=="):
            hi = min(hi, n - (op == "<"))
    return {**box, left.value: (lo, hi)} if lo <= hi else box


class _Planner:
    def __init__(self, machine: MachineIR, names: CIdentifiers) -> None:
        """Prepare declaration and enum lookups once per machine."""
        self.names = names
        self.memo = {}
        self.context = {v.name: storage_type(v, names) for v in machine.context}
        self.domains = {v.name: bounds(v.domain) for v in machine.context}
        self.enums = {v.domain.kind: v.domain.members for v in machine.context if v.domain.members}

    def expression(self, node: Expression, box: Box) -> ExpressionType:
        # Shared guards may be reached under different short-circuit conditions.
        key = (id(node), tuple(box.items()))
        if key not in self.memo:
            self.memo[key] = self._plan(node, box)
        return self.memo[key]

    def _plan(self, node: Expression, box: Box) -> ExpressionType:
        if node.op == "read":
            return ExpressionType(self.context[node.value], box[node.value])
        if node.op == "literal":
            if node.kind in self.enums:
                index = self.enums[node.kind].index(node.value)
                name = self.names.enum_types[node.kind.removeprefix("enum:")]
                return ExpressionType(name, (index, index))
            limits = (int(node.value), int(node.value))
            return ExpressionType(
                "bool" if node.kind == "bool" else integer_type(limits, node.span), limits
            )

        args = [self.expression(node.args[0], box)]
        if len(node.args) == 2:
            if node.op in ("and", "or"):
                box = _narrow(box, node.args[0], node.op == "and")
            args.append(self.expression(node.args[1], box))
        operands = tuple(arg.limits for arg in args)
        limits = operation_interval(node.op, operands)
        # -2**63 is representable, but its positive magnitude is not signed.
        if node.kind == "int" and all(arg.op == "literal" for arg in node.args):
            return ExpressionType(integer_type(limits, node.span), limits, folded=limits[0])
        result = "bool"
        common = None
        if node.args[0].kind == "int":
            # Both input conversions and the operation itself must be lossless.
            ranges = (*operands, limits) if node.kind == "int" else operands
            extent = (min(r[0] for r in ranges), max(r[1] for r in ranges))
            common = integer_type(extent, node.span, arithmetic=True)
            if node.kind == "int":
                result = common
        return ExpressionType(result, limits, common, tuple(args))

    def transition(self, transition: Transition) -> TransitionTypes:
        guard = self.expression(transition.guard, self.domains)
        before = _narrow(self.domains, transition.guard)
        updates = {name: self.expression(expr, before) for name, expr in transition.updates}
        after = before.copy()
        for name, update in updates.items():
            # Actions only run after the destination range check succeeds.
            lo, hi = self.domains[name]
            lower, upper = max(lo, update.limits[0]), min(hi, update.limits[1])
            after[name] = (lower, upper) if lower <= upper else (lo, hi)
        arguments = tuple(
            tuple(self.expression(arg, after) for arg in call.args) for call in transition.actions
        )
        return TransitionTypes(guard, MappingProxyType(updates), arguments)


def map_types(machine: MachineIR, names: CIdentifiers | None = None) -> CTypes:
    """Plan all generated storage and operations, reusing the backend's name map."""
    names = names or map_identifiers(machine)
    planner = _Planner(machine, names)
    return CTypes(
        context=MappingProxyType(planner.context),
        constants=MappingProxyType({c.name: storage_type(c, names) for c in machine.constants}),
        parameters=MappingProxyType(
            {
                a.name: MappingProxyType({p.name: storage_type(p, names) for p in a.params})
                for a in machine.actions
            }
        ),
        transitions=tuple(planner.transition(t) for t in machine.transitions),
    )
