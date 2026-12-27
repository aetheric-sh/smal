# SMAL language

A machine declares its initial state, the events it accepts as inputs and the transitions between states. Run [`smal validate`](cli.md#validating-a-machine) to check a file. See [execution semantics](semantics.md) for how SMAL handles each event.

## A minimal machine

Save this as `light.smal` and run `smal simulate light.smal toggle toggle`. The first event turns the light on. The second returns it to its initial state.

```yaml
machine: Light
initial: Off
events: [toggle]
states:
  Off:
    transitions:
      - on: toggle
        target: On
  On:
    transitions:
      - on: toggle
        target: Off
```

## Machine files

Write one UTF-8 YAML 1.2 document per `.smal` file. SMAL uses the core schema, so `on` is a string. Mapping order has no semantic meaning. The parser rejects duplicate keys, unknown fields, explicit tags, anchors, aliases and merge keys.

Use case-sensitive identifiers matching `[A-Za-z_][A-Za-z0-9_]*`. Reserve `true`, `false`, `and`, `or`, `not` and `else`. State, event, constant, context, guard and enum member names must be distinct across the machine. Actions have a separate namespace.

| Root field | Value |
| --- | --- |
| `machine` | Machine identifier |
| `initial` | One declared state identifier |
| `events` | Nonempty list of distinct event identifiers, without payloads |
| `constants` | Optional mapping of names to compile-time declarations, empty by default |
| `context` | Optional mapping of variable names to declarations, empty by default |
| `guards` | Optional mapping of names to Boolean expressions, empty by default |
| `invariants` | Optional mapping of diagnostic labels to Boolean expressions |
| `actions` | Optional mapping of action names to signatures, empty by default |
| `states` | Nonempty mapping of state names to state definitions |
| `final` | Optional list of distinct declared final states, empty by default |

Every state must be reachable from the initial state when ignoring guards. Check actual reachability separately during exploration.

## Context

Each context variable requires an `initial` literal or constant in its domain. Booleans, integers and distinct enum types are separate value types. Integer widths describe representation and share the same mathematical integer semantics.

| Type | Domain | Example |
| --- | --- | --- |
| `bool` | Two Boolean values | `{type: bool, initial: false}` |
| `int` | Required inclusive integer bounds with `min <= max` | `{type: int, min: 0, max: 2, initial: 0}` |
| Fixed-width integer | Full representation range, optionally narrowed | `{type: uint8, max: 3, initial: 0}` |
| `enum` | Required nonempty list of distinct identifiers in `values` | `{type: enum, values: [idle, crossing], initial: idle}` |

Each enum declaration defines a distinct type. Integer literals use decimal notation. Floating-point values and unbounded declarations are invalid.

### Integer bounds

For context variables and action parameters, `int` requires both inclusive bounds. The backend selects storage. A fixed-width type requests a specific representation and supplies defaults for omitted bounds.

| Width | Signed type | Inclusive range | Unsigned type | Inclusive range |
| --- | --- | --- | --- | --- |
| 8 | `int8` | −128 … 127 | `uint8` | 0 … 255 |
| 16 | `int16` | −32,768 … 32,767 | `uint16` | 0 … 65,535 |
| 32 | `int32` | −2³¹ … 2³¹−1 | `uint32` | 0 … 2³²−1 |
| 64 | `int64` | −2⁶³ … 2⁶³−1 | `uint64` | 0 … 2⁶⁴−1 |

Each bound may be an integer literal or integer constant. Resolve bounds before checking `min <= max`. Reject bounds outside the representation, even if the initial value fits. For example, `uint8` with `max: 3` permits four values, while `max: 300` and `min: -1` are invalid. Narrowing the domain preserves the requested width.

## Constants

Declare immutable values once and reference them by name. The [counter](../examples/counter/counter.smal) shares its limit across the context, increment guard and display parameter.

```yaml
constants:
  START: {type: uint8, value: 0}
  LIMIT: {type: uint8, value: START + 2}
context:
  count: {type: uint8, min: START, max: LIMIT, initial: START}
```

Each constant requires `type` and `value`. Use `bool`, `int`, a fixed-width integer, or `enum` with `ref` naming an enum context declaration. An enum reference selects the declared type without reading its runtime value. A constant has a single possible value, so it takes no `min`, `max` or `initial` fields.

A `value` uses the [expression grammar](#expressions) with only literals, enum members and other constants. Forward references are valid. Check every declaration, including unused ones. Reject undefined names, dependency cycles, runtime reads, type mismatches and results outside the declared representation. For example, `{type: uint8, value: 255 + 1}` is invalid.

Constants can appear in bounds, initial values, guards, update expressions and action arguments. They cannot be update targets. See [compile-time evaluation](semantics.md#compile-time-evaluation).

## Named and inline guards

Write a condition directly in a transition’s `guard` field, or give it a name in the root `guards` mapping. The [traffic light](../examples/traffic_light/traffic_light.smal) uses the same condition for two events.

```yaml
guards:
  crossing_idle: mode == idle

states:
  Red:
    transitions:
      - on: request
        guard: crossing_idle
        update: {waiting: true}
      - on: advance
        guard: waiting and crossing_idle
        update: {waiting: false, mode: crossing}
        actions:
          - call: walk
```

The second guard is equivalent to `guard: waiting and mode == idle`. You can also name that expression by adding `can_walk: waiting and crossing_idle` to the same mapping and writing `guard: can_walk`.

- Each declaration must be a pure Boolean expression. It can reference other guards in any declaration order.
- Reject unknown names and direct or indirect cycles, including in unused declarations. For a cycle, report the reference chain and source locations.
- Guard names are available in guard declarations, transition guards and invariants. Updates and action arguments use ordinary value expressions.
- The [`else` fallback](#fallback-guards) is valid only as a complete transition guard.

## Invariants

An invariant describes a condition that must hold initially and after every completed dispatch, including entry into a final state. Each label is an identifier local to the invariant mapping. Labels appear in diagnostics and cannot be referenced as values.

```yaml
invariants:
  payment_required: not sent or paid
```

This example requires Boolean variables `sent` and `paid`. Conditions may also reference constants, enum members and named guards. The `else` fallback is invalid here. `smal validate` resolves and type-checks these expressions. `smal check` evaluates them on reachable configurations. They never enable or suppress a transition.

## Action declarations

Declare every host action once in the root `actions` mapping. The declaration describes the effects a machine can request. The host supplies the implementation. Use `{}` for an action without parameters.

```yaml
actions:
  display:
    params:
      - {name: value, type: int, min: 0, max: 2}
  notify_reset: {}
```

The optional `params` list defines positional argument order. Each parameter requires a name unique within the signature and a bounded type. Use `type: bool`, an [integer type](#integer-bounds), or `type: enum` with `ref` naming an enum context variable whose type the parameter shares. Parameters have no initial values and introduce no context variables.

A transition's `actions` list calls declared actions in order. For example, a reset can display the updated count before notifying the host.

```yaml
- on: reset
  update: {count: 0}
  actions:
    - {call: display, args: [count]}
    - {call: notify_reset}
```

Reject undeclared calls, missing or extra arguments, type mismatches and provably out-of-bounds arguments. Check integer ranges against the post-update context using the [execution rules](semantics.md#arithmetic-and-updates).

## States and transitions

Each state is a mapping with a required `transitions` list. The enclosing state supplies the source of every transition in that list. Only [final states](#optional-final-states) use `transitions: []`.

Each transition requires `on`, the name of a declared event. The other fields are optional.

| Field | Meaning | Default |
| --- | --- | --- |
| `guard` | Boolean expression or `else` | `true` |
| `target` | Declared destination state | Current state |
| `update` | Mapping from existing variables to expressions of the same type | No writes |
| `actions` | Ordered list of records with a required `call` identifier and optional `args` expression list | No actions |

Omitted arguments mean an empty list. Integer arguments can have different bounds. Reject duplicate transitions and overlapping guards as described in [execution semantics](semantics.md).

### Fallback guards

Use `guard: else` to handle an event when every other guard for that **state and event** is false. Its position in the list makes no difference. Without a fallback, an event with no enabled transition is refused.

```yaml
Idle:
  transitions:
    - on: submit
      guard: balance >= cost
      target: Approved
    - on: submit
      guard: else
      target: Rejected
```

Here a balance equal to the cost selects `Approved`. A smaller balance selects `Rejected`. Other events are unaffected.

Use at most one fallback per state and event. It must accompany at least one ordinary guard. Omit the guard for a single unconditional transition. An unconditional transition already handles every input for that pair, so combining it with a fallback is invalid. The keyword `else` must occupy the entire guard field and cannot appear inside expressions.

### States and pseudostates

Use `initial` to select a starting state and guarded transitions to express decisions. There are no explicit initial, choice or junction nodes or eventless transitions.

### Optional final states

Omit `final` or write `final: []` for a machine that runs indefinitely. To model completion, list one or more possible outcomes and give each an empty transition list in `states`. For example, the [review machine](../examples/review/review.smal) has two outcomes.

```yaml
machine: Review
initial: Pending
final: [Approved, Rejected]
events: [approve, reject]
actions:
  publish: {}
states:
  Pending:
    transitions:
      - on: approve
        target: Approved
        actions:
          - call: publish
      - on: reject
        target: Rejected
  Approved: {transitions: []}
  Rejected: {transitions: []}
```

Only final states may have empty transition lists. Every final state must have an empty list. The initial state must have at least one outgoing transition, so it cannot be final. A final state is an ordinary persistent state marked as a completion outcome in the canonical IR. See [completion](semantics.md#completion) for subsequent inputs.

## Expressions

An expression is a Boolean or integer scalar or a string containing the grammar below. Quote expressions containing YAML punctuation when needed. A bare identifier resolves to a constant, a context variable, an enum member or, in guards and invariants, a named guard. There are no calls, assignments or host-language expressions.

```text
expression = conjunction ("or" conjunction)*
conjunction = negation ("and" negation)*
negation = "not" negation | comparison
comparison = sum (("==" | "!=" | "<" | "<=" | ">" | ">=") sum)?
sum = product (("+" | "-") product)*
product = unary ("*" unary)*
unary = "-" unary | atom
atom = identifier | decimal_digits | "true" | "false" | "(" expression ")"
```

Ignore whitespace between tokens. Repeated operators at the same precedence associate left to right. Arithmetic and ordering require integers. Equality requires matching types. Logical operators require Booleans. Comparisons produce Booleans.

## Examples

- [Turnstile](../examples/turnstile/turnstile.smal) demonstrates state changes and ordered actions.
- [Counter](../examples/counter/counter.smal) demonstrates guarded updates at both bounds.
- [Traffic light](../examples/traffic_light/traffic_light.smal) uses a Boolean and an enum to select between two transitions. The host supplies `advance` explicitly.
