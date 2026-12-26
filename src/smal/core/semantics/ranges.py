"""Conservative interval evaluation and finite-domain witness search."""

from collections.abc import Callable
from itertools import product
from operator import add, ge, gt, le, lt, mul, sub

from smal.core.ir import Domain, Expression, Value

Interval = tuple[int, int]
Box = dict[str, Interval]
_OPERATIONS = {
    "+": add,
    "-": sub,
    "*": mul,
    "<": lt,
    "<=": le,
    ">": gt,
    ">=": ge,
    "and": min,
    "or": max,
}


class SearchLimit(Exception):
    """The search stopped without a proof or counterexample."""


def operation_interval(op: str, operands: tuple[Interval, ...]) -> Interval:
    """Bound one typed operation from the intervals of its immediate operands."""
    left = operands[0]
    if len(operands) == 1:
        offset = 1 if op == "not" else 0
        return offset - left[1], offset - left[0]
    right = operands[1]
    if op in ("==", "!="):
        # Equality may hold in the interior even if all four corners differ.
        possible = left[0] <= right[1] and right[0] <= left[1]
        certain = left[0] == left[1] == right[0] == right[1]
        if op == "!=":
            return int(not possible), int(not certain)
        return int(certain), int(possible)
    values = [_OPERATIONS[op](a, b) for a, b in product(left, right)]
    return min(values), max(values)


def interval(expr: Expression, box: Box, enums: dict[str, tuple[str, ...]]) -> Interval:
    """Enclose every result in a box, encoding Booleans and enum members as integers."""
    memo = {}

    def visit(node: Expression) -> Interval:
        if id(node) not in memo:
            memo[id(node)] = compute(node)
        return memo[id(node)]

    def compute(node: Expression) -> Interval:
        if node.op == "read":
            return box[node.value]
        if node.op == "literal":
            value = node.value
            number = enums[node.kind].index(value) if isinstance(value, str) else int(value)
            return number, number
        operands = (visit(node.args[0]),)
        if len(node.args) == 2:
            operands += (visit(node.args[1]),)
        return operation_interval(node.op, operands)

    return visit(expr)


def bounds(domain: Domain) -> Interval:
    """Return the finite search interval for a variable."""
    if domain.members:
        return 0, len(domain.members) - 1
    if domain.kind == "bool":
        return 0, 1
    return domain.minimum, domain.maximum


def witness(
    domains: dict[str, Domain],
    expressions: tuple[Expression, ...],
    predicate: Callable[[Box], Interval],
    budget: int,
) -> dict[str, Value] | None:
    """Find a satisfying valuation or prove absence by exhausting disjoint boxes."""
    names = set()
    pending = list(expressions)
    seen = set()
    while pending:
        node = pending.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if node.op == "read":
            names.add(node.value)
        pending.extend(node.args)
    stack = [{name: bounds(domains[name]) for name in sorted(names)}]
    while stack:
        if budget <= 0:
            raise SearchLimit
        budget -= 1
        box = stack.pop()
        certain, possible = predicate(box)
        if not possible:
            continue
        if certain:
            result = {}
            for name, (lo, _) in box.items():
                domain = domains[name]
                if domain.members:
                    result[name] = domain.members[lo]
                elif domain.kind == "bool":
                    result[name] = bool(lo)
                else:
                    result[name] = lo
            return result
        name = max(box, key=lambda key: box[key][1] - box[key][0])
        lo, hi = box[name]
        mid = (lo + hi) // 2
        stack.append({**box, name: (mid + 1, hi)})
        stack.append({**box, name: (lo, mid)})
    return None
