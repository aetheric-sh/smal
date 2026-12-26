"""Lower typed SMAL expressions to side-effect-free C11 expressions."""

from smal.codegen.c.identifiers import CIdentifiers
from smal.codegen.c.types import ExpressionType
from smal.core.ir import Expression, Value
from smal.core.semantics.resolution import representation

_OPERATORS = {"and": "&&", "or": "||", "not": "!"}


def emit_literal(value: Value, c_type: str, names: CIdentifiers) -> str:
    """Spell a validated value using stdbool.h, stdint.h or a mapped enumerator."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return names.enum_members[value]
    kind = c_type.removesuffix("_t")
    macro = kind.upper()
    if value < 0:
        # A signed minimum's positive magnitude exceeds the macro's input range.
        if value == representation(kind)[0]:
            return f"{macro}_MIN"
        return f"(-{macro}_C({-value}))"
    return f"{macro}_C({value})"


def emit_expression(
    expression: Expression,
    plan: ExpressionType,
    names: CIdentifiers,
    *,
    context: str = "machine->context",
) -> str:
    """Emit an IR expression using its matching type plan and C context lvalue.

    The caller supplies the old context for guards and simultaneous updates,
    and the checked, staged context for effect arguments.
    """
    memo: dict[tuple[int, int], str] = {}

    def emit(node: Expression, types: ExpressionType) -> str:
        key = (id(node), id(types))
        if key not in memo:
            memo[key] = render(node, types)
        return memo[key]

    def render(node: Expression, types: ExpressionType) -> str:
        if types.folded is not None:
            return emit_literal(types.folded, types.result, names)
        if node.op == "literal":
            return emit_literal(node.value, types.result, names)
        if node.op == "read":
            return f"({context}).{names.context_fields[node.value]}"

        # Avoid C type-limit warnings for predicates proven true or false.
        if node.kind == "bool" and types.limits[0] == types.limits[1]:
            return emit_literal(bool(types.limits[0]), "bool", names)

        operands = []
        for arg, child in zip(node.args, types.args, strict=True):
            text = emit(arg, child)
            # Cast before the operation. Casting the result cannot repair overflow.
            if types.operand_type is not None and child.result != types.operand_type:
                text = f"({types.operand_type}){text}"
            operands.append(text)
        op = _OPERATORS.get(node.op, node.op)
        if len(operands) == 1:
            return f"({op}{operands[0]})"
        left, right = operands
        # Repeated references to the same pure guard need not expand exponentially.
        if left == right:
            if op in ("&&", "||"):
                return left
            if op in ("==", "!=", "<", "<=", ">", ">="):
                return "true" if op in ("==", "<=", ">=") else "false"
        return f"({left} {op} {right})"

    return emit(expression, plan)
