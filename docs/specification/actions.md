# Actions and effects

[Specification index](README.md) · Phase 1 draft

Compose named actions, update values and request host effects.

## Named actions and composition

Each declaration in the top-level `actions` sequence requires a unique `name` and an ordered `operations` sequence. State `entry` and `exit` lists and transition `actions` lists MUST contain only references to declared actions. Inline operations in these lists are invalid.

A `call` operation names another action. Validation MUST reject unresolved references and direct or indirect recursion. Calling the same action more than once is valid when the calls do not form a cycle.

```yaml
effects:
  - name: EnableMotor
  - name: NotifyHost

actions:
  - name: StartMotor
    operations:
      - emit: [EnableMotor]
  - name: InitializeSystem
    operations:
      - call: StartMotor
      - emit: [NotifyHost]

transitions:
  - src: Idle
    evt: Start
    actions: [InitializeSystem]
    tgt: Running
```

Here, `InitializeSystem` runs all of `StartMotor` before requesting `NotifyHost`. Both requests remain provisional until the macrostep succeeds.

## Assignments

Each assignment MUST specify a `set` destination and exactly one of `value` or `expr`. Validation MUST reject assignments with both fields or neither field. The destination MUST begin with `context.` or `outputs.` and resolve to a writable declaration, even when the name is unique. Validation MUST reject unqualified destinations, unknown destinations and writes to read-only namespaces.

Use `value` for a literal scalar, sequence or structure mapping. Strings in `value` are literal text, even when they resemble expressions. Use `expr` for an expression string evaluated when the operation runs.

These actions use the declarations in [Inputs, outputs and context](data.md#inputs-outputs-and-context).

```yaml
actions:
  - name: ResetCooling
    operations:
      - set: outputs.fan_enabled
        value: false
      - set: context.retry_count
        value: 0
  - name: UpdateCooling
    operations:
      - set: outputs.fan_enabled
        expr: context.retry_count > 0
```

Evaluate assignments in operation order using the current working values. The result MUST satisfy the destination type and constraints. Subsequent operations in the same region see the updated value. Expression references follow the [name resolution rules](expressions.md#name-resolution-and-namespaces).

## String character replacement

Use indexed `set` to replace one [string character](types.md#string-indexing) in a writable output or context variable. The replacement must be a non-NUL `char8`. [Whole-string assignment](types.md#string-assignment) can change the length within capacity. The vector operations `append`, `remove_at` and `clear` do not apply to strings.

```yaml
context:
  - {name: message, type: string<8>, default_value: "ready"}
  - {name: position, type: uint8, default_value: 0}

actions:
  - name: ReplaceCharacter
    operations:
      - set: context.message[context.position]
        value: "R"
```

With the defaults, the result is `"Ready"` with length 5 and capacity 8.

## Vector operations

Use a writable vector in `context` or `outputs`. Apply each operation to the current working value in declaration order.

| Operation | Additional fields | Behavior |
|---|---|---|
| `append` | Exactly one of `value` or `expr` | Add one element at the end if space remains. |
| `remove_at` | `index` | Remove the indexed element and shift later elements left by one, preserving order. |
| `clear` | None | Set length to zero without changing capacity. Clearing an empty vector succeeds. |
| `set` with an indexed destination | Exactly one of `value` or `expr` | Replace an existing element without changing length. |

```yaml
context:
  - name: samples
    type: vector<uint16, 16>
    default_value: []

actions:
  - name: EditSamples
    operations:
      - append: context.samples
        value: 10
      - append: context.samples
        value: 20
      - set: context.samples[0]
        expr: context.samples[1]
      - remove_at: context.samples
        index: 1
  - name: ResetSamples
    operations:
      - clear: context.samples
```

Starting from the default, `EditSamples` leaves `[20]`. Both `append` and indexed `set` follow the [assignment rules](#assignments) for element types and constraints. For `remove_at` and indexed `set`, the index must be an integer in the current range `0 <= index < len(vector)`. Appending to a full vector fails. Apply the [collection bounds and rollback rules](types.md#arrays-and-bounded-vectors) to every operation. Fixed arrays support indexed assignment only among these element operations.

Both bracketed indices and the `index` field of `remove_at` accept [integer expressions](expressions.md#collection-indexing). For example, given a `uint8` context variable `position` and the vector above, these operations copy the next sample into the current slot and then remove the next sample.

```yaml
operations:
  - set: context.samples[context.position]
    expr: context.samples[context.position + 1]
  - remove_at: context.samples
    index: context.position + 1
```

## Effects

The optional top-level `effects` sequence declares one-shot requests to the host. Each declaration requires a unique `name` and MAY include an `id` ([Numeric identifiers](format.md#numeric-identifiers)), a `description` and a `parameters` sequence. Each parameter requires a name unique within the effect and an explicit type. Omitting `parameters` declares a parameterless effect.

Within an action’s `operations` sequence ([Actions](actions.md#named-actions-and-composition)), an `emit` sequence lists requests in emission order. Use a bare effect name for a parameterless request. For a parameterized request, `effect` names the declaration and `args` maps each parameter name to a literal or expression. Validation MUST reject unknown effects, missing or extra arguments, and incompatible argument types.

```yaml
effects:
  - name: SendMessage
    id: 1
    parameters:
      - name: code
        type: uint16
  - name: NotifyHost

actions:
  - name: ReportStatus
    operations:
      - emit:
          - effect: SendMessage
            args: {code: 10}
          - effect: SendMessage
            args: {code: 20}
          - NotifyHost
```

The host receives two independent messages followed by one notification on successful delivery. The [execution rules](execution.md#guards-actions-and-state-hierarchy) define argument capture. Effects have no direct return value. The host reports results through later events and input snapshots.

## Effect arguments

Each entry in `args` accepts a literal directly, a single-key `expr` mapping containing an expression string, or a single-key `value` mapping containing an explicit literal. Evaluate expressions at emission using the current working values.

```yaml
args:
  code: 42
  enabled: {expr: outputs.fan_enabled}
  data: {value: {expr: "example"}}
```

Recognize wrappers only at the outermost level of each argument. In this fragment, `data` receives a structure with a field named `expr` containing the literal text `example`. A literal structure whose sole field is `expr` or `value` MUST use the explicit literal wrapper. All other mappings represent literal structures. Apply the declared parameter type and constraints to the resulting value in every form.
