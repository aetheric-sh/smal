"""Resolve declarations, compile-time values and expression types."""

from dataclasses import replace
from graphlib import CycleError, TopologicalSorter
from typing import NoReturn

from smal.core.ast.machine import Machine
from smal.core.ast.types import EnumVariable
from smal.core.diagnostics import Diagnostic, Severity, SourceLocation, SourceSpan
from smal.core.expressions import nodes
from smal.core.ir import Action, Binding, Domain, Expression, Value
from smal.core.loader import YamlPath
from smal.core.semantics.ranges import interval

_ORIGIN = SourceLocation("<machine>", 1, 1)


class SemanticError(ValueError):
    """A validation error preventing safe lowering."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        """Expose the primary error and any related locations."""
        self.diagnostic = diagnostic
        super().__init__(str(diagnostic))


def fail(code: str, message: str, span: SourceSpan, *related: SourceSpan) -> NoReturn:
    """Stop lowering before dependent checks produce misleading errors."""
    raise SemanticError(Diagnostic(code, Severity.ERROR, message, span, related))


def require(actual: str, expected: str, span: SourceSpan) -> None:
    """Require exact value types, independently of storage width."""
    if actual != expected:
        fail("SMAL2003", f"Expected {expected}, got {actual}", span)


def representation(name: str) -> tuple[int, int]:
    """Compute signed or unsigned representation bounds."""
    bits = int(name.split("int")[1])
    limit = 1 << (bits - int(name.startswith("int")))
    return (0 if name.startswith("u") else -limit), limit - 1


def references(node: nodes.Expression) -> set[str]:
    """Collect symbols before sorting forward references."""
    if isinstance(node, nodes.Name):
        return {node.name}
    if isinstance(node, nodes.Binary):
        return references(node.left) | references(node.right)
    if isinstance(node, nodes.Unary):
        return references(node.operand)
    return set()


class Resolver:
    """Per-machine symbol tables used only during lowering."""

    def __init__(self, machine: Machine) -> None:
        """Initialize declaration tables for one independent validation."""
        self.machine = machine
        self.enums: dict[str, tuple[str, ...]] = {}
        self.values: dict[str, Expression] = {}
        self.constants: dict[str, Binding] = {}
        self.domains: dict[str, Domain] = {}
        self.context: dict[str, Binding] = {}
        self.actions: dict[str, Action] = {}
        self.guards: dict[str, Expression] = {}

    def span(self, path: YamlPath, *, key: bool = False) -> SourceSpan:
        """Locate a field or its nearest authored parent."""
        return (
            self.machine.span(path, key=key)
            or self.machine.span(path)
            or self.machine.span(path[:-1])
            or SourceSpan(_ORIGIN, _ORIGIN)
        )

    def declare(self) -> None:
        """Check the shared namespace and register all enum literals."""
        symbols = {}

        def register(name, path):
            span = self.span(path, key=True)
            if name in symbols:
                fail("SMAL2001", f"Duplicate symbol {name!r}", span, symbols[name])
            symbols[name] = span

        for section in ("states", "constants", "context", "guards"):
            for name in getattr(self.machine, section):
                register(name, (section, name))
        for i, name in enumerate(self.machine.events):
            register(name, ("events", i))
        for name, variable in self.machine.context.items():
            if isinstance(variable, EnumVariable):
                kind = f"enum:{name}"
                self.enums[kind] = tuple(variable.values)
                for i, member in enumerate(variable.values):
                    path = ("context", name, "values", i)
                    register(member, path)
                    self.values[member] = Expression(kind, "literal", self.span(path), value=member)

    def resolve(self, node: nodes.Expression, *, guard: bool = False) -> Expression:
        """Resolve reads and infer expression types without executing host code."""
        span = node.span
        if isinstance(node, (nodes.IntegerLiteral, nodes.BooleanLiteral)):
            kind = "bool" if isinstance(node, nodes.BooleanLiteral) else "int"
            return Expression(kind, "literal", span, value=node.value)
        if isinstance(node, nodes.Name):
            value = self.values.get(node.name)
            if guard and node.name in self.guards:
                value = self.guards[node.name]
            if value is None:
                fail("SMAL2002", f"Unknown or unavailable name {node.name!r}", span)
            return replace(value, span=span, definition=value.span)
        op = node.operator
        if isinstance(node, nodes.Unary):
            operand = self.resolve(node.operand, guard=guard)
            kind = "bool" if op == "not" else "int"
            require(operand.kind, kind, operand.span)
            return Expression(kind, op, span, (operand,))
        left = self.resolve(node.left, guard=guard)
        right = self.resolve(node.right, guard=guard)
        if op in ("==", "!="):
            require(right.kind, left.kind, right.span)
        else:
            expected = "bool" if op in ("and", "or") else "int"
            for arg in (left, right):
                require(arg.kind, expected, arg.span)
        return Expression("int" if op in ("+", "-", "*") else "bool", op, span, (left, right))

    def definitions(self, section: str) -> None:
        """Resolve all constants or named guards, including unused declarations."""
        declarations = getattr(self.machine, section)
        guards = section == "guards"
        expressions = {
            name: self.machine.expression((section, name) if guards else (section, name, "value"))
            for name in sorted(declarations)
        }
        graph = TopologicalSorter()
        for name, node in expressions.items():
            graph.add(name, *sorted(references(node) & declarations.keys()))
        try:
            order = tuple(graph.static_order())
        except CycleError as error:
            cycle = error.args[1]
            fail(
                "SMAL2004",
                "Circular reference: " + " -> ".join(cycle),
                *(self.span((section, n), key=True) for n in cycle[:-1]),
            )
        for name in order:
            expr = self.resolve(expressions[name], guard=guards)
            if guards:
                require(expr.kind, "bool", expr.span)
                self.guards[name] = expr
                continue
            declaration = declarations[name]
            path = (section, name)
            kind = self.kind(declaration, path)
            require(expr.kind, kind, expr.span)
            number = interval(expr, {}, self.enums)[0]
            value = number
            if kind == "bool":
                value = bool(number)
            elif kind in self.enums:
                value = self.enums[kind][number]
            elif declaration.type != "int":
                lo, hi = representation(declaration.type)
                if not lo <= value <= hi:
                    fail("SMAL2005", f"Constant {name!r} exceeds {declaration.type}", expr.span)
            domain = Domain(kind, declaration.type, number, number, self.enums.get(kind, ()))
            self.constants[name] = Binding(name, domain, self.span(path, key=True), value)
            self.values[name] = Expression(kind, "literal", expr.span, value=value)

    def kind(self, declaration, path: YamlPath) -> str:
        """Resolve nominal enum references separately from integral storage."""
        if declaration.type == "enum":
            kind = f"enum:{declaration.ref}"
            if kind not in self.enums:
                fail("SMAL2002", f"Unknown enum {declaration.ref!r}", self.span((*path, "ref")))
            return kind
        return "bool" if declaration.type == "bool" else "int"

    def literal(self, value: Value, kind: str, path: YamlPath) -> Value:
        """Resolve a constant or literal in a domain declaration."""
        if isinstance(value, str):
            symbol = self.values.get(value)
            if symbol is None or symbol.op != "literal":
                fail(
                    "SMAL2002",
                    f"Expected a constant or enum member, got {value!r}",
                    self.span(path),
                )
            require(symbol.kind, kind, self.span(path))
            return symbol.value
        require("bool" if isinstance(value, bool) else "int", kind, self.span(path))
        return value

    def domain(self, declaration, path: YamlPath) -> Domain:
        """Validate inclusive constraints against the storage representation."""
        if isinstance(declaration, EnumVariable):
            return Domain(f"enum:{path[-1]}", "enum", members=tuple(declaration.values))
        kind = self.kind(declaration, path)
        storage = declaration.type
        if kind != "int":
            return Domain(kind, storage, members=self.enums.get(kind, ()))
        limits = representation(storage) if storage != "int" else None
        bounds = []
        for i, field in enumerate(("min", "max")):
            raw = getattr(declaration, field)
            location = (*path, field)
            value = limits[i] if raw is None else self.literal(raw, kind, location)
            if limits and not limits[0] <= value <= limits[1]:
                fail("SMAL2005", f"{field} exceeds {storage}", self.span(location))
            bounds.append(value)
        if bounds[0] > bounds[1]:
            fail("SMAL2005", "Minimum exceeds maximum", self.span(path))
        return Domain(kind, storage, *bounds)

    def build(self) -> None:
        """Resolve compile-time declarations before exposing runtime context."""
        self.declare()
        self.definitions("constants")
        for name, var in sorted(self.machine.context.items()):
            path = ("context", name)
            domain = self.domain(var, path)
            initial = (*path, "initial")
            value = self.literal(var.initial, domain.kind, initial)
            if domain.kind == "int" and not domain.minimum <= value <= domain.maximum:
                fail("SMAL2005", f"Initial value outside bounds of {name!r}", self.span(initial))
            self.domains[name] = domain
            self.context[name] = Binding(name, domain, self.span(path, key=True), value)
        for name, action in sorted(self.machine.actions.items()):
            path = ("actions", name)
            params = []
            for i, param in enumerate(action.params):
                location = (*path, "params", i)
                params.append(
                    Binding(param.name, self.domain(param, location), self.span(location))
                )
            self.actions[name] = Action(name, tuple(params), self.span(path, key=True))
        for name, binding in self.context.items():
            self.values[name] = Expression(binding.domain.kind, "read", binding.span, value=name)
        self.definitions("guards")
