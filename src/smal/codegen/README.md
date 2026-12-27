# SMAL code generation

The C backend generates allocation-free C11 using table, matrix or switch dispatch. For command examples and output options, see [Generating C](../../../docs/cli.md#generating-c). This guide covers the Python backend, template customization and verification.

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

## Package layout

```text
codegen/
├── __init__.py
├── backend.py          # Backend protocol and generated files
├── renderer.py         # Jinja2 setup and deterministic file rendering
└── c/
    ├── __init__.py
    ├── backend.py      # Lower machine IR into the C model
    ├── options.py      # C generation options
    ├── identifiers.py  # Map symbols to valid, unique C names
    ├── types.py        # Select storage and arithmetic types
    ├── expressions.py  # Emit typed value and guard expressions
    ├── statements.py   # Emit ordered operations and temporaries
    ├── model.py        # Define the data passed to C templates
    └── templates/
        ├── machine.h.j2
        ├── machine.c.j2   # Shared API implementation and switch dispatch
        ├── macros/        # Reusable C declarations and implementations
        ├── table.c.j2     # Transition records and dispatcher (default)
        ├── matrix.c.j2    # State/event function pointer matrix
        └── verify.c.j2    # Standalone verification probe
```

## In-memory generation contract

`smal.codegen.Backend` is a structural protocol. Each configured backend implements `generate(machine: MachineIR) -> tuple[GeneratedFile, ...]`. A `GeneratedFile` holds a relative `pathlib.Path` and text content. The backend returns unique paths in deterministic order. The caller selects the output directory and handles writes.

`smal.codegen.c.COptions()` leaves the symbol prefix to the machine name mapper. An explicit `COptions(prefix="device")` requests symbols such as `device_dispatch`. The prefix applies to symbols only. Choose `dispatch="table"` (default), `dispatch="matrix"` or `dispatch="switch"` independently of the prefix. The packaged Jinja2 templates render the header first, then the implementation. Missing template attributes raise an error.

Run this from the repository root to write both files under `build/generated` while preserving the hand-written counter reference.

```python
from pathlib import Path

from smal import Machine
from smal.codegen.c import CBackend
from smal.core.semantics import lower

machine = lower(Machine.from_file(Path("examples/counter/counter.smal")))
output = Path("build/generated")
output.mkdir(parents=True, exist_ok=True)
for artifact in CBackend().generate(machine):
    (output / artifact.path).write_text(artifact.content, encoding="utf-8", newline="\n")
```

Compile the generated source with `cc -std=c11 -Wall -Wextra -Werror -pedantic -c build/generated/counter.c -o build/generated/counter.o`.

## Composing C templates

Use [`smal generate --template`](../../../docs/cli.md#custom-templates) or pass a tuple of template paths to `CBackend.generate`. Both use the same strict Jinja environment. Only render trusted templates.

```python
from pathlib import Path

from smal import Machine
from smal.codegen.c import CBackend, COptions
from smal.core.semantics import lower

machine = lower(Machine.from_file("examples/counter/counter.smal"))
backend = CBackend(COptions(prefix="device"))
files = backend.generate(machine, templates=(Path("examples/templates/enums.h.j2"),))
print(files[0].content)
```

The [example template](../../../examples/templates/enums.h.j2) imports `macros/declarations.j2` and renders every enum. For one template you can supply `filename="device_enums.h"`. Generation returns files in argument order and leaves disk writes to the caller.

| Template variable | Contents |
| --- | --- |
| `machine` | Validated [machine IR](../core/ir.py), including the original machine name and events |
| `model` | [C target model](c/model.py) with mapped declarations, expressions and transitions |
| `names` | `model.names`, including the file stem, header guard and function names |
| `types`, `symbols` | `names.types` and `names.symbols` with the selected C prefix |
| `dispatch` | Selected strategy (`table`, `matrix` or `switch`) |
| `source_template` | Packaged implementation template for that strategy |

To wrap the standard header, use `{% include "machine.h.j2" %}`. To customize a source block while preserving the selected strategy, extend the source template and call `super()`.

```jinja
{% extends source_template %}
{% block handlers %}
/* Handlers for {{ machine.name }} */
{{ super() }}
{% endblock %}
```

The packaged implementation includes `{{ names.file_stem }}.h`. Keep the corresponding header filename when wrapping it.

The public macros take explicit arguments and can be imported without `with context`.
Nonempty declarations include a trailing newline. Use `-}}` to suppress whitespace
after a call when you want adjacent declarations.

| Module under `macros/` | Public calls |
| --- | --- |
| `declarations.j2` | `constants(model.constants)`, `enum(spec)` for one member of `model.enums`, `struct(name, fields)` for nonempty fields with C `type` and `name` |
| `machine.j2` | `context(model)`, `struct(model)`, `step_result(model)`, `public_api(model)`, `init(model)` |
| `effects.j2` | `declarations(model)` emits payloads and the effect type |

Context and effect declarations render empty when unused. Follow
[`machine.h.j2`](c/templates/machine.h.j2) for declaration order and the maximum
effect count definition. The dispatch strategy modules and shared bounds checks
are internal. The source templates retain the `handlers` and `dispatch` blocks.

## Dispatch strategies

```python
from smal.codegen.c import CBackend, COptions
from smal.verification import verify

backend = CBackend(COptions(dispatch="table", prefix="device"))
header, source = backend.generate(machine)
result = verify(machine, backend=backend)
```

**Table** is the default. The generated `static const` array contains one row per IR transition. A machine with two guarded alternatives for the same state and event has two rows. The dispatcher checks the input and snapshot, then scans the array in canonical IR order. A null guard is unconditional. The first matching row selects a target, an optional update and an ordered chain of effect callbacks. The table consumes one record per transition and the worst case examines every row.

Each row uses a named transition type with separate function pointer types for guards, updates and effects. For example, this `turnstile_transition_t` row stages `unlock` followed by `beep` when the locked turnstile receives a coin.

```c
{
    .source = TURNSTILE_STATE_LOCKED,
    .event = TURNSTILE_EVENT_COIN,
    .guard = NULL,
    .target = TURNSTILE_STATE_UNLOCKED,
    .update = NULL,
    .effects = {
        turnstile_effects_unlock,
        turnstile_effects_beep,
    },
    .effect_count = 2u,
},
```

Each row reserves enough callback slots for the machine's longest action list. Shorter lists leave unused slots, so a single long chain can increase the size of the entire table. Rows without actions default to zero effects. If the machine has no action calls, the generator omits the effect fields and loop.

Updates read the original snapshot and write a staged copy. Each callback receives that copy as a const pointer and fills one slot in the step's effects array. Identical callback bodies can be shared across rows and repeated calls retain their positions. Different argument expressions can produce distinct callbacks for the same action.

Only a successful step commits the new snapshot. A failed range check discards the staged updates and all earlier effects. The host performs external actions after dispatch succeeds.

**Matrix** is the former `table` implementation. It indexes a read-only function pointer matrix using validated state and event enums. A populated cell calls one handler for the pair, including all of its guarded alternatives. The matrix consumes one pointer per state/event combination. Empty slots refuse the input.

**Switch** is the previous default. It selects a state handler, then switches on the event. The compiler chooses how to implement the branches.

All three strategies share the header, initialization, context validation and typed assignment logic. Unmatched guards and declared inputs in final states produce refusals. Run `smal verify FILE --dispatch STRATEGY` for each implementation. The report command records the selection in the reproduction command and JSON `dispatch` field.

## C identifiers

Call `map_identifiers(ir, options)` from `smal.codegen.c` once per machine. Use the returned read-only tables throughout lowering and rendering. The keys retain the original SMAL spelling. The mapper uses Pydantic's `to_snake` for derived names and preserves the spelling of an explicit function and type prefix.

| Input | Default C name |
| --- | --- |
| Machine `TrafficLight` | `traffic_light_t` |
| State `Red` | `TRAFFIC_LIGHT_STATE_RED` |
| Event `advance` | `TRAFFIC_LIGHT_EVENT_ADVANCE` |
| Context enum `mode`, member `idle` | `traffic_light_mode_t`, `TRAFFIC_LIGHT_MODE_IDLE` |
| Action `walk` | `TRAFFIC_LIGHT_ACTION_WALK` |
| Context field `switch` | `switch_2` |

Fixed API names take precedence over user declarations. Within each category, sorted SMAL names claim identifiers in order. Collisions and reserved names receive suffixes starting at `_2`. Struct and union fields have independent scopes, including a separate parameter scope for each action. The mapper avoids leading underscores, C11 keywords and names from the reference header's standard includes. Allocation is per machine. Choose distinct prefixes when linking machines whose names normalize alike.

## C type planning

Call `map_types(ir, names)` after `map_identifiers(ir, options)`. Passing the same name map preserves prefix overrides and collision handling for enum types. The resulting `CTypes` contains read-only storage tables keyed by SMAL names and one plan per IR transition in the same order.

- Fixed-width integer declarations retain their requested width. Generic integers use the smallest exact-width type covering their inclusive bounds, unsigned for nonnegative domains. Booleans use `bool`. Enum parameters and constants share the context declaration's nominal C type.
- Each `ExpressionType` records the result type and inclusive bounds. For integer operations, cast operands to `operand_type` **before** applying the operator. This common type must cover every operand and the mathematical result. Comparisons return `bool`. A non-null `folded` value replaces the operation with a literal, including the signed 64-bit minimum.
- Arithmetic uses at least 32 bits to avoid narrow integer promotion surprises. Two full-range `uint16_t` values multiply in `uint32_t`. Subtracting one from an unrestricted `uint32_t` uses `int64_t` because zero is possible.
- Bounds reflect simple comparisons on paths reaching a short-circuit operand or guarded update. Update expressions share the pre-transition context. Action arguments use the post-update bounds after successful assignment checks.

The planner raises `CTypeError` with diagnostic `SMAL3001` if no supported type can cover a required range. Analysis is conservative. Correlations between variables or more complex guards may require a wider type than the exact reachable values would need.

## C expressions

Use `emit_expression(expression, plan, names)` with the matching IR node and its type plan. For transition index `i`, pair `machine.transitions[i].guard` with `types.transitions[i].guard`. The default context is `machine->context`. Supply a staged context such as `context="next"` for action arguments after the simultaneous updates have been checked.

The emitter groups operations explicitly and casts operands before arithmetic and comparisons. It uses C's short-circuit operators and simplifies predicates with proven constant results. `emit_literal(value, c_type, names)` spells typed values using `<stdint.h>`, `<stdbool.h>` and the machine's enum member names. Signed minima use `INTn_MIN` so their positive magnitudes never need to fit the signed type.

## C transition statements

`emit_statements(machine, names, types)` returns one guarded C block per transition, in IR order. The enclosing dispatcher selects a state and event, emits the corresponding blocks, and returns a refusal if every guard is false. A false guard must allow the next matching block to run.

Each block stages the target state and context in a local copy named `next`. Every update reads `machine->context`. Action arguments then read `next.context`, and effects are stored in transition call order in a local step. When a destination bound cannot be proven, the block checks a temporary in the expression's type before casting to storage. A violation returns a fresh error step with `ERROR_RANGE` and zero effects. The only write to the caller's machine is the final `*machine = next`.

The enclosing C model must size the effects array and its count field for the largest action list in a transition. The [counter header](../../../examples/counter/counter.h) illustrates the layout for one effect.

## C target model

`build_model(machine, options)` in `smal.codegen.c` accepts validated `MachineIR` and optional `COptions`. It returns a frozen `CModel` with resolved declarations, initial values and checks for caller-owned context. Each state groups transition blocks by event in IR order. Final states have no handler. Dispatch must distinguish unknown events from declared events with no matching transition.

Templates can omit context storage when `context` is empty and the argument union when `payloads` is empty. `max_effects` counts calls on the longest action list, including repeated calls. Omit the effects array when this count is zero. `effect_count_type` can represent the full count.

## Backend responsibilities

A backend takes a validated machine and generation options, builds a target model, and renders a deterministic set of named files. Unsupported constructs should produce diagnostics tied to the original source location.

Use [resolved constants and bounds](../../../docs/semantics.md#compile-time-evaluation) from core. Emit constants as target-safe literals or compile-time definitions. Map explicit widths to the corresponding C `intN_t` or `uintN_t` for context and action parameters. Infer storage for generic `int` from its effective bounds. Select arithmetic types independently and widen operands before an operation when necessary. Diagnose unsupported widths or intermediate ranges at the source expression.

1. **Map identifiers and types.** Assign stable names, handle reserved words and collisions, and select types for both stored values and intermediate results.
2. **Emit expressions.** Recursively translate literals, variable references, and unary and binary operations. Preserve grouping, short-circuit behavior, signedness, and the DSL's arithmetic rules.
3. **Emit statements.** Derive typed effect records from declared action signatures and preserve parameter order. Stage effects until all range checks succeed. Evaluate updates against the old context and action arguments against the staged context. The host executes the returned effects.
4. **Build the dispatch structure.** Table, matrix and switch strategies share the C mappers and emitters. Each strategy supplies its own dispatch layout and any required helper declarations.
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
if (((uint32_t)(machine->context).x < (uint32_t)UINT8_C(10)) && (machine->context).enabled) {
    example_t next = *machine;
    next.context.x = (uint8_t)(machine->context).y;
    next.context.y = (uint8_t)(machine->context).x;
    *machine = next;
}
```

With `enabled` true and `(x, y) = (2, 7)`, the result must be `(7, 2)`. Assigning directly to `x` before reading it for the second update would produce `(7, 7)`. All three C dispatch strategies should pass this regression test.

## Verification

[`smal verify`](../../../docs/cli.md#verifying-generated-c) uses `smal.verification` to compile the public C API with a separate probe from `verify.c.j2`. Only the verification builds include the probe. `smal generate` continues to return the header and implementation.

The reference checker records configurations in breadth-first discovery order and retains a shortest path to each. For deterministic machines with no hidden storage, equality of the initial snapshots and of each successor implies that all reachable pairs have equal snapshots. The verifier can therefore restore each discovered configuration and test every declared event, including refusals and events in final states. A mismatch ends the search with the path to that configuration followed by the failing input.

Each standalone process reports its initialized state and context first. It then reads batches of independent snapshots and events. Each response contains the resulting state, context in IR order, result, error, effect count and ordered action names with positional arguments. The protocol represents Booleans as 0 or 1 and enum members by declaration index. Integer values travel as decimal text to preserve the entire signed and unsigned 64-bit ranges.

The strict and sanitized binaries must each return exactly one response per dispatch and exit cleanly. A reachable range error fails the reference checks even when both binaries correctly report the error, preserve the snapshot and emit no effects. The verifier tests that failing dispatch separately to diagnose rollback defects.
