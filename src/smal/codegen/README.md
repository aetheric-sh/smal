# SMAL code generation

This document describes the proposed code generation architecture. The first backend will generate allocation-free C using switch-based dispatch. Table-driven C, C++, and Rust are planned extensions. See the [implementation roadmap](../../../docs/roadmap.md).

## Pipeline

```text
YAML → AST → semantic validation → canonical IR
                                      ├── reference interpreter
                                      └── target backend → target model → Jinja2 → source files
```

| Representation | Owner | Contents |
| --- | --- | --- |
| Abstract syntax tree (AST) | Core | DSL constructs as written, including source locations for diagnostics |
| Canonical intermediate representation (IR) | Core | Resolved symbols, bounded types, typed expressions, normalized transitions, and execution order |
| Target model | Language backend | Target identifiers, declarations, expressions, ordered statements, and dispatch structure ready for rendering |

Code generation starts at the canonical IR. Core [normalizes fallback guards](../../../docs/semantics.md#guard-normalization) into Boolean expressions. Backends receive no pseudostates or special `else` guards. The reference interpreter consumes the same IR independently so that it can check the behavior of compiled output without relying on backend translation logic.

## Proposed package layout

```text
codegen/
├── __init__.py
├── backend.py          # Backend contract and generation options
├── renderer.py         # Jinja2 setup and deterministic file rendering
└── c/
    ├── __init__.py
    ├── backend.py      # Lower machine IR into the C model
    ├── identifiers.py  # Map symbols to valid, unique C names
    ├── types.py        # Select storage and arithmetic types
    ├── expressions.py  # Emit typed value and guard expressions
    ├── statements.py   # Emit ordered operations and temporaries
    ├── model.py        # Define the data passed to C templates
    └── templates/
        ├── machine.h.j2
        └── machine.c.j2
```

Add future language packages alongside `c/`. Start with C-specific emitters and extract shared traversal or interfaces when a second backend demonstrates the need.

## Backend responsibilities

A backend takes a validated machine and generation options, builds a target model, and renders a deterministic set of named files. Unsupported constructs should produce diagnostics tied to the original source location.

Use [resolved constants and bounds](../../../docs/semantics.md#compile-time-evaluation) from core. Emit constants as target-safe literals or compile-time definitions. Map explicit widths to the corresponding C `intN_t` or `uintN_t` for context and action parameters. Infer storage for generic `int` from its effective bounds. Select arithmetic types independently and widen operands before an operation when necessary. Diagnose unsupported widths or intermediate ranges at the source expression.

1. **Map identifiers and types.** Assign stable names, handle reserved words and collisions, and select types for both stored values and intermediate results.
2. **Emit expressions.** Recursively translate literals, variable references, and unary and binary operations. Preserve grouping, short-circuit behavior, signedness, and the DSL's arithmetic rules.
3. **Emit statements.** Derive typed effect records from declared action signatures and preserve parameter order. Stage effects until all range checks succeed. Implement context updates, state changes, event raises, and action calls in the order specified by the IR. Keep queue operations and host effects out of guard evaluation.
4. **Build the dispatch structure.** Switch and table strategies share the C mappers and emitters. Each strategy supplies its own dispatch layout and any required helper declarations.
5. **Render files.** Jinja2 templates organize declarations, boilerplate, and formatting. Built-in and custom templates consume the same target model. Resolve operators, type conversions, and update ordering before rendering.

## Worked example

Consider this illustrative transition fragment with Boolean `enabled` and two unsigned 8-bit context variables, `x` and `y`.

```yaml
guard: x < 10 and enabled
update:
  x: y
  y: x
```

The expression emitter translates the guard into a C Boolean expression. The statement emitter implements simultaneous updates by evaluating both right-hand sides against the original context before committing either write.

```c
if ((machine->x < 10) && machine->enabled) {
    const uint8_t next_x = machine->y;
    const uint8_t next_y = machine->x;
    machine->x = next_x;
    machine->y = next_y;
}
```

With `enabled` true and `(x, y) = (2, 7)`, the result must be `(7, 2)`. Assigning directly to `x` before reading it for the second update would produce `(7, 7)`. Both C dispatch strategies should pass this regression test.

## Verification

- Unit-test name collisions, operator grouping, integer boundaries, and statement ordering.
- Compare rendered artifacts with reviewed fixtures and generate twice to check byte-for-byte determinism.
- Compile generated C with strict warnings. Check that machine storage is bounded and requires no dynamic allocation.
- Compare compiled behavior against the reference interpreter for every reachable configuration and modeled input. Include refusal, context, state, ordered action arguments, queues, timers, and errors as supported.
- Repeat equivalence checks under ASan and UBSan. Verify each backend, dispatch strategy, and template set separately before claiming equivalence for its output.
