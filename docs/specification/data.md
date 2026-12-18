# Data declarations and events

[Specification index](README.md) · Phase 1 draft

Declare types, constants, runtime data and the events a machine accepts.

## Type declarations

The optional top-level `types` sequence contains all user-defined types. Omission is equivalent to an empty sequence. Every entry MUST have a unique `name` in the type namespace and a `kind` discriminator. The Pydantic model represents the entries as a discriminated union using `kind`. Missing and unknown discriminators are validation errors.

| `kind` | Required besides `name` and `kind` | Meaning |
|---|---|---|
| `alias` | `type` | Transparent alias of the referenced type |
| `distinct` | `type` | Separate type identity with optional `constraints` |
| `enum` | `values` | Enumeration with optional `storage_type`, `flags`, `include_null` and `include_count` |
| `struct` | `fields` | Sequence of named, typed fields with optional defaults |

```yaml
types:
  - name: DeviceStatus
    kind: struct
    fields:
      - name: id
        type: DeviceId
      - name: battery
        type: BatteryPercentage
      - name: permissions
        type: Permissions

  - name: DeviceId
    kind: alias
    type: uint32

  - name: BatteryPercentage
    kind: distinct
    type: uint8
    constraints:
      min: 0
      max: 100

  - name: Permissions
    kind: enum
    storage_type: uint8
    flags: true
    values: [Read, Write, Execute]
```

Declarations MAY reference types defined later in the sequence, as `DeviceStatus` does above. Resolve references after collecting all type names. Reject unknown types and dependency cycles, including cycles through fields and collection elements. The [type system](types.md) defines identity, representation, assignment and constraint semantics.

## Constant declarations

The optional top-level `constants` field is a sequence of named declarations. Omission is equivalent to an empty sequence. Names MUST be unique in the constants namespace. Each declaration MUST contain exactly one of `value` and `expr`.

| Field | Requirement | Meaning |
|---|---|---|
| `name` | Required | Constant identifier under [Identifier syntax](format.md#identifier-syntax) |
| `type` | Optional | Explicit destination type |
| `value` | Exclusive with `expr` | Literal scalar, sequence or structure mapping |
| `expr` | Exclusive with `value` | Expression evaluated at compile time |
| `description` | Optional | Human-readable documentation |
| `unit` | Optional | Descriptive unit |
| `radix` | Optional | Preferred integer display format |
| `metadata` | Optional | Application-specific annotations |

A string in `value` is literal text. Only `expr` denotes a computation. Documentation, units, display preferences and metadata do not affect evaluation. Resolve constant references at compile time and reject cycles or references to runtime data. Apply the [literal and constant rules](types.md#literals-and-constants) to typed and untyped declarations.

```yaml
types:
  - name: Position
    kind: struct
    fields:
      - name: x
        type: int16
      - name: y
        type: int16

constants:
  - name: SENSOR_COUNT
    value: 8

  - name: BUFFER_SIZE
    type: uint16
    expr: SENSOR_COUNT * 16
    unit: bytes

  - name: DEFAULT_POSITION
    type: Position
    value: {x: 0, y: 0}

  - name: LOOKUP_TABLE
    type: array<uint8, 4>
    value: [0, 10, 20, 30]
```

## Inputs, outputs and context

Declare runtime data in three separate top-level sequences. Each section is optional and defaults to an empty sequence. The section determines ownership and access.

| Section | Purpose | Machine access | Initialization |
|---|---|---|---|
| `inputs` | Host observations | Read-only | The host supplies a snapshot at startup, on each external dispatch, on each time advance and on explicit graceful shutdown. |
| `outputs` | Persistent values exposed to the host | Read and write | Each declaration requires `default_value`. |
| `context` | Internal instance memory | Read and write | Each declaration requires `default_value`. |

Each declaration MUST specify a `name` unique within its section and a `type`. Optional fields are `description`, `constraints`, `unit` and `metadata`. Expression references MUST include the section name even when the variable name is unique ([Namespace qualification in expressions](data.md#namespace-qualification-in-expressions)).

Uniqueness is local to each runtime namespace. For example, `inputs.speed`, `outputs.speed` and `context.speed` may coexist. A second declaration of `speed` within `inputs` is invalid. The language requires no naming prefix.

Variable constraints apply together with all inherited [type constraints](types.md#declarative-value-constraints). A variable MAY narrow the permitted values. It cannot relax the declared type’s requirements. Defaults MUST satisfy the type and all applicable constraints. Initialization and reset restore the declared output and context defaults.

```yaml
inputs:
  - name: temperature
    type: float32
    unit: Celsius

outputs:
  - name: fan_enabled
    type: bool
    default_value: false

context:
  - name: retry_count
    type: uint8
    default_value: 0
    constraints:
      max: 5
```

## Complete input snapshots

Input declarations MUST NOT specify `default_value`. Every declared input is required at startup, on each external dispatch, on each time advance and on explicit graceful shutdown, even when no transition reads it. Machines with no declared inputs require no snapshot.

The host supplies the complete snapshot. In the example above, the host must supply `temperature` on every external dispatch. A prior reading cannot fill an omitted field. See [dispatch semantics](execution.md#run-to-completion-dispatch).

## Namespace qualification in expressions

In every expression, reference runtime data through `inputs.`, `outputs.` or `context.`. This requirement applies to guards, assignment values and effect arguments. Constants and enum members MAY appear unqualified when unambiguous under the [name resolution rules](expressions.md#name-resolution-and-namespaces).

For example, given a `uint8` constant `MAX_RETRIES` and the declarations in [Inputs, outputs and context](data.md#inputs-outputs-and-context), the expression `context.retry_count < MAX_RETRIES` is valid. Writing `retry_count < MAX_RETRIES` fails validation. The fully qualified form `context.retry_count < constants.MAX_RETRIES` is also valid.

## Events

The top-level `events` sequence declares named triggers. Each event has a unique `name` and MAY include a numeric `id` ([Numeric identifiers](format.md#numeric-identifiers)) and a `description`. Both external and internal events carry only their identity. Event declarations MUST NOT include a `payload` field.

```yaml
inputs:
  - name: requested_speed
    type: uint16

events:
  - name: SetSpeed
    description: Apply the requested speed.
  - name: Stop
```

In this example, a handler for `SetSpeed` reads `inputs.requested_speed`. Under [Complete input snapshots](data.md#complete-input-snapshots), the host also supplies that input at startup and when dispatching `Stop`, even if the handler ignores it.

For example, the following declarations resolve to `Start = 5`, `Stop = 2`, `Reset = 1` and `Pause = 3`. The explicit ID of `Reset` is reserved before assigning an ID to `Stop`.

```yaml
events:
  - name: Start
    id: 5
  - name: Stop
  - name: Reset
    id: 1
  - name: Pause
```
