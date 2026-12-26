"""Normalize transitions and check graph, determinism and assignment safety."""

from collections import defaultdict
from dataclasses import replace
from itertools import combinations

from smal.core.ast.machine import Machine
from smal.core.ast.machine import Transition as TransitionAST
from smal.core.diagnostics import Diagnostic, Severity, ValidationPhase, ValidationProgress
from smal.core.ir import Call, Domain, Expression, MachineIR, Transition
from smal.core.loader import YamlPath
from smal.core.semantics.ranges import SearchLimit, interval, witness
from smal.core.semantics.resolution import Resolver, fail, require

DEFAULT_SEARCH_LIMIT = 10_000


class _Lowering(Resolver):
    def __init__(self, machine: Machine, budget: int, progress: ValidationProgress) -> None:
        """Allocate a separate analysis budget for each proof obligation."""
        super().__init__(machine)
        self.budget = budget
        self.progress = progress
        progress.predicates = len(machine.invariants)
        progress.guard_pairs = progress.range_checks = 0
        progress.warnings.clear()

    def graph(self) -> None:
        machine = self.machine
        if machine.initial not in machine.states:
            fail("SMAL2101", f"Unknown initial state {machine.initial!r}", self.span(("initial",)))
        for i, state in enumerate(machine.final):
            if state not in machine.states or state == machine.initial:
                fail("SMAL2102", f"Invalid final state {state!r}", self.span(("final", i)))
        edges = defaultdict(set)
        for name, state in machine.states.items():
            path = ("states", name, "transitions")
            if bool(state.transitions) == (name in machine.final):
                fail(
                    "SMAL2102",
                    "Only final states must have no outgoing transitions",
                    self.span(path),
                )
            for i, t in enumerate(state.transitions):
                if t.on not in machine.events:
                    fail("SMAL2101", f"Unknown event {t.on!r}", self.span((*path, i, "on")))
                if t.target and t.target not in machine.states:
                    fail(
                        "SMAL2101", f"Unknown target {t.target!r}", self.span((*path, i, "target"))
                    )
                edges[name].add(t.target or name)
        reached = set()
        pending = {machine.initial}
        while pending:
            name = pending.pop()
            reached.add(name)
            pending.update(edges[name] - reached)
        for name in sorted(machine.states.keys() - reached):
            fail("SMAL2103", f"Unreachable state {name!r}", self.span(("states", name), key=True))

    def transition(self, state: str, t: TransitionAST, path: YamlPath) -> Transition:
        span = self.span(path)
        node = self.machine.expression((*path, "guard"))
        guard = (
            self.resolve(node, guard=True)
            if node
            else Expression("bool", "literal", span, value=True)
        )
        require(guard.kind, "bool", guard.span)
        updates = []
        for name in sorted(t.update):
            location = (*path, "update", name)
            if name not in self.domains:
                fail("SMAL2002", f"Unknown update target {name!r}", self.span(location, key=True))
            value = self.resolve(self.machine.expression(location))
            require(value.kind, self.domains[name].kind, value.span)
            updates.append((name, value))
        calls = []
        for i, call in enumerate(t.actions):
            location = (*path, "actions", i)
            action = self.actions.get(call.call)
            if action is None:
                fail("SMAL2201", f"Unknown action {call.call!r}", self.span((*location, "call")))
            if len(action.params) != len(call.args):
                fail(
                    "SMAL2201",
                    f"Expected {len(action.params)} arguments for {call.call!r}",
                    self.span(location),
                    action.span,
                )
            args = []
            for j, param in enumerate(action.params):
                value = self.resolve(self.machine.expression((*location, "args", j)))
                require(value.kind, param.domain.kind, value.span)
                args.append(value)
            calls.append(Call(call.call, tuple(args), self.span(location)))
        return Transition(state, t.on, t.target or state, guard, tuple(updates), tuple(calls), span)

    def check_overlap(self, a: Transition, b: Transition) -> None:
        self.progress.guard_pairs += 1
        if a == b:
            fail("SMAL2104", "Duplicate transition", b.span, a.span)
        guards = (a.guard, b.guard)

        def overlap(box):
            left, right = (interval(g, box, self.enums) for g in guards)
            return min(left[0], right[0]), min(left[1], right[1])

        try:
            match = witness(self.domains, guards, overlap, self.budget)
        except SearchLimit:
            fail(
                "SMAL2106",
                "Guard overlap inconclusive: analysis limit reached",
                b.guard.span,
                a.guard.span,
            )
        if match is not None:
            fail(
                "SMAL2105",
                f"Overlapping guards for {a.source}.{a.event}, witness {match}",
                b.guard.span,
                a.guard.span,
            )

    def group(self, state: str, indices: list[int]) -> list[Transition]:
        ordinary = []
        fallback = None
        fallback_span = None
        for i in indices:
            t = self.machine.states[state].transitions[i]
            path = ("states", state, "transitions", i)
            lowered = self.transition(state, t, path)
            if t.guard == "else":
                if fallback:
                    fail("SMAL2107", "Multiple fallback guards", lowered.span, fallback.span)
                fallback = lowered
                fallback_span = self.span((*path, "guard"))
            else:
                ordinary.append(lowered)
        if fallback:
            if not ordinary or any(
                t.guard.op == "literal" and t.guard.value is True for t in ordinary
            ):
                fail("SMAL2107", "Fallback requires conditional alternatives", fallback_span)
            combined = ordinary[0].guard
            for t in ordinary[1:]:
                combined = Expression("bool", "or", fallback_span, (combined, t.guard))
            guard = Expression("bool", "not", fallback_span, (combined,))
            fallback = replace(fallback, guard=guard)
        for a, b in combinations(ordinary, 2):
            self.check_overlap(a, b)
        if fallback:
            ordinary.append(fallback)
        return ordinary

    def check_range(
        self, t: Transition, expr: Expression, domain: Domain, label: str, *, post: bool = False
    ) -> None:
        if domain.kind != "int":
            return
        self.progress.range_checks += 1
        updates = t.updates if post else ()

        def violation(box):
            enabled = interval(t.guard, box, self.enums)
            if not enabled[1]:
                return 0, 0
            # All right-hand sides see the same old box, even during swaps.
            after = {**box, **{name: interval(rhs, box, self.enums) for name, rhs in updates}}
            lo, hi = interval(expr, after, self.enums)
            outside = hi < domain.minimum or lo > domain.maximum
            unsafe = lo < domain.minimum or hi > domain.maximum
            return int(enabled[0] and outside), int(unsafe)

        expressions = (t.guard, expr, *(rhs for _, rhs in updates))
        try:
            match = witness(self.domains, expressions, violation, self.budget)
        except SearchLimit:
            self.progress.warnings.append(
                Diagnostic(
                    "SMAL2203",
                    Severity.WARNING,
                    f"Range of {label} unresolved; runtime check required",
                    expr.span,
                )
            )
            return
        if match is not None:
            fail(
                "SMAL2202",
                f"{label} outside {domain.minimum}..{domain.maximum}, witness {match}",
                expr.span,
            )

    def run(self) -> MachineIR:
        self.progress.phase = ValidationPhase.DECLARATIONS
        self.build()
        self.progress.phase = ValidationPhase.GRAPH
        self.graph()
        self.progress.phase = ValidationPhase.INVARIANTS
        machine = self.machine
        invariants = []
        for name in sorted(machine.invariants):
            predicate = self.resolve(machine.expression(("invariants", name)), guard=True)
            require(predicate.kind, "bool", predicate.span)
            invariants.append((name, predicate))
        self.progress.phase = ValidationPhase.TRANSITIONS
        transitions = []
        for state, definition in sorted(machine.states.items()):
            groups = defaultdict(list)
            for i, t in enumerate(definition.transitions):
                groups[t.on].append(i)
            for event in sorted(groups):
                transitions.extend(self.group(state, groups[event]))
        self.progress.phase = ValidationPhase.RANGES
        for t in transitions:
            for name, expr in t.updates:
                self.check_range(t, expr, self.domains[name], name)
            for call in t.actions:
                for arg, param in zip(call.args, self.actions[call.name].params, strict=True):
                    self.check_range(t, arg, param.domain, f"{call.name}.{param.name}", post=True)
        return MachineIR(
            machine.machine,
            machine.initial,
            tuple(sorted(machine.states)),
            tuple(sorted(machine.events)),
            tuple(sorted(machine.final)),
            tuple(self.constants[k] for k in sorted(self.constants)),
            tuple(self.context.values()),
            tuple(self.actions.values()),
            tuple(transitions),
            tuple(self.progress.warnings),
            tuple(invariants),
        )


def lower(
    machine: Machine,
    *,
    search_limit: int = DEFAULT_SEARCH_LIMIT,
    progress: ValidationProgress | None = None,
) -> MachineIR:
    """Validate an AST and return immutable IR or raise SemanticError.

    The search limit counts interval boxes per overlap or range check.
    """
    analysis = _Lowering(machine, search_limit, progress or ValidationProgress())
    try:
        return analysis.run()
    except RecursionError:
        fail("SMAL2006", "Expression exceeds semantic analysis depth", analysis.span(()))
