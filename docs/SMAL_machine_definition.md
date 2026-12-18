# SMAL Language Specification — Machine Definition

**Authoring draft** · Restricted YAML 1.2 and proposed Python model

This document describes how to write, read and edit one state machine. The [execution specification](SMAL_execution_semantics.md) defines behavior and language compatibility. Examples use an illustrative language version. The current loader does not yet enforce the versioned format.

## 1. Document format

Restricted YAML 1.2 is the sole serialization format for `.smal` files. Each file MUST contain exactly one UTF-8 document with a mapping at its root. Readers and writers MUST follow the restrictions in §1.2. Nested mappings describe individual objects. Sequences describe collections of declarations and ordered operations. Comments are allowed.

### 1.1 Example

```yaml
smal:
  language_version: "1.0.0"

machine: Turnstile
version: "2.3.1"
description: A coin unlocks the turnstile for one person to pass.

states:
  - name: Start
    type: initial
  - name: Locked
  - name: Unlocked

events:
  - name: CoinInserted
  - name: PersonPassed

transitions:
  - src: Start
    tgt: Locked
  - src: Locked
    evt: CoinInserted
    tgt: Unlocked
  - src: Unlocked
    evt: PersonPassed
    tgt: Locked
```

### 1.2 Document rules

- Require `smal.language_version`, `machine`, `version`, `states` and `transitions`. The language version selects the schema. The machine version identifies the developer’s revision.
- Use unique string keys at every mapping level. Reject duplicates before constructing a dictionary, including duplicates in metadata and extensions.
- Use lowercase `true` and `false` for Boolean literals. Treat identifiers such as `On`, `Off`, `Yes` and `No` as strings. Preserve numeric literal precision until SMAL type checking.
- Reject custom tags, anchors, aliases and merge keys. Loading a document never imports or executes source code.
- Top-level key order has no semantic significance. Preserve sequence order. Use sequences wherever operation order matters. Transition declaration order never breaks a priority tie.
- Reject unknown fields and unsupported features according to the declared language version. Allow open-ended data only at declared extension points.

## 2. Python library contract

The public authoring object is a Pydantic model. Each language version resolves to a compatible schema with typed nested models for states, events, transitions and other declarations. In Python, `name` corresponds to the YAML key `machine`. Serialization uses the external field names.

### 2.1 Parsing and validation

All parsing entry points must complete the following checks before returning a machine.

1. Decode the document safely and retain source locations for diagnostics.
2. Check the language declaration before interpreting version-dependent fields. Follow [§11](SMAL_execution_semantics.md#11-language-versioning-and-compatibility) for unsupported and unversioned definitions.
3. Validate field types, required fields, bounds and allowed combinations with Pydantic. Prevent implicit coercions that change SMAL values.
4. Validate the whole definition. Resolve names, check references, enforce initial-state and hierarchy rules, type-check expressions and reject statically provable violations.
5. Return the validated authoring model. Preserve declared composite endpoints and other source-level choices. Compute execution-specific representations separately.

Workspace analysis may add checks and corrections. It cannot disable language requirements. Runtime-dependent failures and behavioral verification remain separate from parsing.

Diagnostics should identify the source file, field path, line and column when available, and a corrective explanation. For example, an unknown target in the second transition should identify `transitions[1].tgt` and the unresolved state name.

### 2.2 Proposed API

```python
from smal.schemas.machine import Machine

machine = Machine.from_file("turnstile.smal")
print(machine.name, machine.smal.language_version)
print([state.name for state in machine.states])

machine.description = "One coin permits one passage."
machine.to_file("revised.smal")

text = machine.to_yaml()
restored = Machine.from_yaml(text)
```

The model must support construction from Python data through `Machine.model_validate(data)` with the same structural and semantic checks. File and string parsing additionally enforce YAML-specific rules.

Revalidate the entire machine before serialization or compilation, including changes to nested collections. A failed validation must leave an existing destination untouched. Reading a serialized machine must preserve its declared versions, behavior, metadata and extension data. See §2.5 for serialization modes.

### 2.3 Mutation and transactional editing

The authoring model is mutable. Direct field assignments, including assignments on nested models, MUST validate the assigned field immediately. A rejected assignment leaves the previous value intact. Field validation alone cannot guarantee that references across the machine remain valid. In-place collection edits such as `append()` may bypass assignment validation. The whole-machine checks in §2.2 still apply.

Use `machine.edit()` for coordinated changes. It yields an isolated working copy, including nested models and collections. Field validation remains active while references may temporarily be inconsistent. On normal exit, validate the entire draft under §2.1 and commit all changes to the original machine atomically. If the block raises an exception or validation fails, discard the draft, leave the original unchanged and propagate the error.

For example, rename `Locked` in the turnstile from §1.1 and update its transition endpoints in the same transaction.

```python
with machine.edit() as draft:
    locked = next(state for state in draft.states if state.name == "Locked")
    locked.name = "Secured"
    for transition in draft.transitions:
        if transition.src == "Locked":
            transition.src = "Secured"
        if transition.tgt == "Locked":
            transition.tgt = "Secured"
```

Leaving any endpoint pointing to `Locked` would fail validation at commit. A successful commit updates the in-memory machine. Saving the file remains a separate operation.

### 2.4 Source maps

Retain YAML source locations in a separate `machine.source_map`. A machine constructed from Python data MAY have no source map. Source metadata MUST be excluded from serialization and model equality.

Look up fields and collection elements by their current model paths, using zero-based sequence indexes. Each available location identifies the original filename when known, start line, start column, end line and end column. Return `None` when no reliable location exists.

```python
if machine.source_map is not None:
    location = machine.source_map.lookup("transitions[0].tgt")
    if location is not None:
        print(location.filename, location.line, location.column)
```

In §1.1 this lookup identifies the first transition’s target, `Locked`. After a reorder, a lookup MUST follow the element now at that index. Preserve accurate associations for unchanged data. If a new or modified field or a moved element cannot be mapped reliably, invalidate its location. Never reuse a previous occupant’s location based on its index alone.

A transaction MUST commit source map changes together with the edited machine. A discarded draft leaves the original source map unchanged.

### 2.5 YAML serialization modes

Both `to_yaml()` and `to_file()` accept an optional `mode`. When omitted, machines loaded from YAML default to `preserve`. Machines constructed from Python data default to `canonical`. Both modes MUST revalidate the complete machine before serialization (§2.2) and preserve sequence order, declared versions, behavior, metadata and extension data.

| Mode | Output |
|---|---|
| `preserve` | Reuse the original YAML wherever possible. An unchanged file should round-trip byte-for-byte. After edits, retain unaffected comments, whitespace, quoting, key order and block or flow style wherever possible. |
| `canonical` | Produce deterministic, standardized YAML from the validated model. Original comments and formatting are not guaranteed. |

```python
machine = Machine.from_file("turnstile.smal")
machine.description = "One coin permits one passage."
machine.to_file("revised.smal", mode="preserve")
canonical_text = machine.to_yaml(mode="canonical")
```

If preservation fails, report a diagnostic before any potentially destructive rewrite. Never silently fall back to canonical output. Leave the destination untouched when preservation would require such a fallback, so the caller can explicitly select `canonical`.

## 3. Identifiers and naming conventions

### 3.1 Language requirements

Each identifier MUST match `[A-Za-z][A-Za-z0-9_]*` in full. Names are case-sensitive and MUST be unique within the applicable namespace. Reserved language keywords and namespace names cannot be redeclared. In a qualified reference such as `context.motor_speed`, the dot separates identifiers. See [name resolution and namespaces](SMAL_execution_semantics.md#104-name-resolution-and-namespaces).

### 3.2 Naming policies

Users and workspaces MAY enforce naming styles by declaration category through validation policies. Without an applicable style rule, any name meeting §3.1 is permitted. Policies cannot relax the language requirements or change name resolution.

| Declaration | Suggested style | Example |
|---|---|---|
| Machines, states, events, actions, guards, types and enum members | PascalCase | `MotorController` |
| Constants | UPPER_SNAKE_CASE | `MAX_SPEED` |
| Context variables, inputs, outputs and functions | snake_case | `motor_speed` |

### 3.3 Generated names

Backends MAY transform names for the target language without modifying the authored identifiers. If distinct declarations map to the same generated identifier in a target scope, compilation MUST report the collision and identify the conflicting declarations. For example, a backend that uppercases state names could map both `Idle` and `IDLE` to `IDLE`.

### 3.4 Numeric identifiers

States, events, actions, guards and effects MAY declare an explicit `id`. Each category has its own machine-wide ID space. Explicit IDs MUST be positive integers unique within that category. Zero denotes the absence of an identifier. These rules do not apply to enumeration member values.

Resolve each category independently. First reserve all explicit IDs, rejecting duplicates. Then visit declarations without IDs in declaration order, assigning each the lowest unused positive integer. Explicit IDs remain unchanged. Workspace policies MAY require explicit IDs.

Implicit IDs can change when declarations are inserted, removed or reordered. Use explicit IDs when firmware, communication protocols or stored traces depend on stable values.

## 4. Machine identity and documentation

Machine identity and documentation appear at the document root. The following header precedes the state and transition declarations.

```yaml
smal:
  language_version: "1.0.0"

machine: MotorController
version: "1.0.0"
description: |
  Controls the **primary drive motor**.
  A fault requires an explicit reset.

documentation:
  authors:
    - name: Engineering
      email: engineering@example.com
  license: MIT
  repository: https://example.com/motor
  tags: [motor, embedded]

metadata:
  project: DriveSystem
  component_id: MC-001

extensions:
  smal.codegen.c:
    header_guard: MOTOR_CONTROLLER_H
```

| Field | Required | Value |
|---|---|---|
| `smal` | Yes | Language declaration under §1.2 |
| `machine` | Yes | Machine identifier under §3.1 |
| `version` | Yes | Semantic version of the machine revision |
| `description` | No | Single-line or multiline text that may contain Markdown |
| `documentation` | No | Structured documentation mapping |
| `metadata` | No | Application-defined mapping of declarative data |
| `extensions` | No | Mapping of provider-qualified names to tool or plugin configuration |

The optional fields of `documentation` are `authors` (a sequence of records with a required `name` and optional `email`), `license` and `repository` (strings), and `tags` (a sequence of strings). Author names and tags are text, independent of identifier rules.

Descriptions, documentation and metadata MUST NOT affect execution. Generator settings belong under the corresponding extension key. For example, the C header guard belongs at `extensions["smal.codegen.c"].header_guard`. The dots in the provider-qualified key are part of a single YAML key.

Serialization MUST preserve metadata and extension data, including entries for unavailable providers. Extensions follow the [language extension rules](SMAL_execution_semantics.md#115-forward-compatibility-and-extension-points).

## 5. Type declarations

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

Declarations MAY reference types defined later in the sequence, as `DeviceStatus` does above. Resolve references after collecting all type names. Reject unknown types and dependency cycles, including cycles through fields and collection elements. The [type system](SMAL_execution_semantics.md#9-type-system) defines identity, representation, assignment and constraint semantics.

## 6. Constant declarations

The optional top-level `constants` field is a sequence of named declarations. Omission is equivalent to an empty sequence. Names MUST be unique in the constants namespace. Each declaration MUST contain exactly one of `value` and `expr`.

| Field | Requirement | Meaning |
|---|---|---|
| `name` | Required | Constant identifier under §3.1 |
| `type` | Optional | Explicit destination type |
| `value` | Exclusive with `expr` | Literal scalar, sequence or structure mapping |
| `expr` | Exclusive with `value` | Expression evaluated at compile time |
| `description` | Optional | Human-readable documentation |
| `unit` | Optional | Descriptive unit |
| `radix` | Optional | Preferred integer display format |
| `metadata` | Optional | Application-specific annotations |

A string in `value` is literal text. Only `expr` denotes a computation. Documentation, units, display preferences and metadata do not affect evaluation. Resolve constant references at compile time and reject cycles or references to runtime data. Apply the [literal and constant rules](SMAL_execution_semantics.md#912-literals-and-constants) to typed and untyped declarations.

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

## 7. Inputs, outputs and context

Declare runtime data in three separate top-level sequences. Each section is optional and defaults to an empty sequence. The section determines ownership and access.

| Section | Purpose | Machine access | Initialization |
|---|---|---|---|
| `inputs` | Host observations | Read-only | The host supplies a snapshot at startup, on each external dispatch and on each time advance. |
| `outputs` | Persistent values exposed to the host | Read and write | Each declaration requires `default_value`. |
| `context` | Internal instance memory | Read and write | Each declaration requires `default_value`. |

Each declaration MUST specify a `name` unique within its section and a `type`. Optional fields are `description`, `constraints`, `unit` and `metadata`. Expression references MUST include the section name even when the variable name is unique (§7.2).

Variable constraints apply together with all inherited [type constraints](SMAL_execution_semantics.md#914-declarative-value-constraints). A variable MAY narrow the permitted values. It cannot relax the declared type’s requirements. Defaults MUST satisfy the type and all applicable constraints. Initialization and reset restore the declared output and context defaults.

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

### 7.1 Complete input snapshots

Input declarations MUST NOT specify `default_value`. Every declared input is required at startup, on each external dispatch and on each time advance, even when no transition reads it. Machines with no declared inputs require no snapshot.

The host supplies the complete snapshot. In the example above, the host must supply `temperature` on every external dispatch. A prior reading cannot fill an omitted field. See [dispatch semantics](SMAL_execution_semantics.md#3-run-to-completion-dispatch).

### 7.2 Namespace qualification in expressions

In every expression, reference runtime data through `inputs.`, `outputs.` or `context.`. This requirement applies to guards, assignment values and effect arguments. Constants and enum members MAY appear unqualified when unambiguous under the [name resolution rules](SMAL_execution_semantics.md#104-name-resolution-and-namespaces).

For example, given a `uint8` constant `MAX_RETRIES` and the declarations in §7, the expression `context.retry_count < MAX_RETRIES` is valid. Writing `retry_count < MAX_RETRIES` fails validation. The fully qualified form `context.retry_count < constants.MAX_RETRIES` is also valid.

## 8. Events

The top-level `events` sequence declares named triggers. Each event has a unique `name` and MAY include a numeric `id` (§3.4) and a `description`. Both external and internal events carry only their identity. Event declarations MUST NOT include a `payload` field.

```yaml
inputs:
  - name: requested_speed
    type: uint16

events:
  - name: SetSpeed
    description: Apply the requested speed.
  - name: Stop
```

In this example, a handler for `SetSpeed` reads `inputs.requested_speed`. Under §7.1, the host also supplies that input at startup and when dispatching `Stop`, even if the handler ignores it.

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

## 9. Effects

The optional top-level `effects` sequence declares one-shot requests to the host. Each declaration requires a unique `name` and MAY include an `id` (§3.4), a `description` and a `parameters` sequence. Each parameter requires a name unique within the effect and an explicit type. Omitting `parameters` declares a parameterless effect.

Within an action’s `operations` sequence (§12), an `emit` sequence lists requests in emission order. Use a bare effect name for a parameterless request. For a parameterized request, `effect` names the declaration and `args` maps each parameter name to a literal or expression. Validation MUST reject unknown effects, missing or extra arguments, and incompatible argument types.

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

The host receives two independent messages followed by one notification on successful delivery. The [execution rules](SMAL_execution_semantics.md#5-guards-actions-and-state-hierarchy) define argument capture. Effects have no direct return value. The host reports results through later events and input snapshots.

### 9.1 Effect arguments

Each entry in `args` accepts a literal directly, a single-key `expr` mapping containing an expression string, or a single-key `value` mapping containing an explicit literal. Evaluate expressions at emission using the current working values.

```yaml
args:
  code: 42
  enabled: {expr: outputs.fan_enabled}
  data: {value: {expr: "example"}}
```

Recognize wrappers only at the outermost level of each argument. In this fragment, `data` receives a structure with a field named `expr` containing the literal text `example`. A literal structure whose sole field is `expr` or `value` MUST use the explicit literal wrapper. All other mappings represent literal structures. Apply the declared parameter type and constraints to the resulting value in every form.

## 10. States and hierarchy

### 10.1 State declarations and nesting

The top-level `states` sequence declares the root states. Each state MUST be a mapping with a `name`. Optional fields include `id` (§3.4), `type`, `description` and `metadata`. Nesting determines parentage at every depth. A separate `parent` field is invalid.

A composite state MUST declare exactly one child collection, either `substates` for sequential behavior or `regions` for concurrent behavior. Only composite states may contain these fields. The loader MUST infer an omitted `type` from the fields present.

| Child collections present | Omitted type | Explicit type |
|---|---|---|
| Neither | `simple` | A non-composite state type |
| Only `substates` or only `regions` | `composite` | Only `composite` |
| Both | Invalid | Invalid |

The same rules apply recursively. In this fragment, `Operating` is composite, `Running` and `Paused` are simple, and `BeginOperation` is the initial pseudostate within `Operating`.

```yaml
states:
  - name: Start
    type: initial
  - name: Idle
  - name: Operating
    substates:
      - name: BeginOperation
        type: initial
      - name: Running
      - name: Paused
```

### 10.2 State names and references

State names MUST be unique among siblings. Different parents MAY contain children with the same name. Numeric state IDs remain unique across the entire machine (§3.4).

Every state reference MUST use the complete path from the root, with identifiers separated by dots. A root state’s name is its entire path. Validation MUST reject abbreviated or relative paths even when the leaf name is unique. State declarations use only the local name.

For the hierarchy in §10.1, the following transition fragment uses complete paths.

```yaml
transitions:
  - src: Start
    tgt: Idle
  - src: Operating.BeginOperation
    tgt: Operating.Running
```

The target `Running` alone is invalid. In expressions, the explicit namespace form is `states.Operating.Running`. Diagnostics and execution traces MUST identify states by their full paths.

### 10.3 Entry and exit actions

Simple and composite states MAY declare `entry` and `exit` as ordered sequences of action identifiers. Omission is equivalent to an empty sequence. Each identifier MUST resolve to an action in the top-level `actions` sequence. Validation MUST reject inline action definitions, unknown references and either field on a pseudostate.

```yaml
outputs:
  - name: motor_enabled
    type: bool
    default_value: false

actions:
  - name: EnableMotor
    sets: {motor_enabled: true}
  - name: DisableMotor
    sets: {motor_enabled: false}

states:
  - name: Running
    entry: [EnableMotor]
    exit: [DisableMotor]
```

In this fragment, a self-transition on `Running` executes `DisableMotor`, then the transition’s actions, then `EnableMotor`. An internal transition executes only its own actions.

### 10.4 Concurrent regions

A concurrent composite MUST declare at least two entries in its ordered `regions` sequence. Each region requires a `name` unique within the composite and a `states` sequence containing exactly one direct initial state. Regions MAY include a `description` and `metadata`. Their states may themselves be composites.

Regions are structural containers. A transition MUST name a state as its source or target. Include each enclosing region name in the complete state path (§10.2). Sibling state names need only be unique within their own region.

```yaml
states:
  - name: Operating
    regions:
      - name: Network
        states:
          - name: Start
            type: initial
          - name: Connecting
      - name: Monitoring
        states:
          - name: Start
            type: initial
          - name: Sampling

transitions:
  - src: Operating.Network.Start
    tgt: Operating.Network.Connecting
  - src: Operating.Monitoring.Start
    tgt: Operating.Monitoring.Sampling
```

In this fragment, entering `Operating` activates both regions. Network executes before Monitoring because it appears first in `regions`. Reordering regions can change effect order. Reordering transitions cannot break a selection tie.

### 10.5 Pseudostates

Declare pseudostates alongside behavioral states in the applicable `states` or `substates` sequence. Each pseudostate requires a `name` and an explicit `type`. It MAY include `id`, `description` and `metadata`. It MUST NOT declare `entry` or `exit` actions, `substates` or `regions`. The ordinary state identifier and path rules apply.

Validation MUST enforce the following restrictions on declared transitions. Implicit activation of an initial pseudostate does not count as an incoming transition.

| Type | Incoming transitions | Outgoing transitions |
|---|---|---|
| `initial` | None | Exactly one unconditional completion transition |
| `final`, `terminal` | At least one | None |
| `decision` | At least one | At least two completion branches |
| `junction` | At least one | At least one completion branch |
| `entry` | From outside the enclosing composite | Into the composite |
| `exit` | From inside the enclosing composite | Outside the composite |
| `fork` | Exactly one | At least two |
| `join` | At least two | Exactly one |

The `entry` and `exit` pseudostates require an enclosing composite. The type name `error` is reserved for future use. See [pseudostate execution semantics](SMAL_execution_semantics.md#51-pseudostates).

### 10.6 Fork and join region participation

The validator MUST infer participants from fully qualified state paths. Fork and join declarations MUST NOT include a `participants` field. For each fork or join, the participating regions MUST belong to the same concurrent composite.

- **Fork.** Resolve each outgoing `tgt` to its region within the composite. Every region MUST have exactly one branch. Missing or duplicate region targets are errors.
- **Join.** Resolve each incoming `src` to its region within the composite. At least two distinct regions MUST participate. A join MAY synchronize a subset of the composite’s regions. It waits for one arrival from each participating region.

For example, a fork targeting `Operating.Network.Connecting` and `Operating.Monitoring.Sampling` covers both regions in §10.4. Adding a third region to `Operating` requires a third fork branch. An existing join with incoming transitions from only Network and Monitoring continues to wait for those two regions.

## 11. Transitions

### 11.1 Declaration syntax

`transitions` MUST be a sequence of mappings. Authors MAY mix YAML block and flow (inline) mappings within the same sequence. Both styles use the same Pydantic transition model and validation rules.

This fragment is equivalent to the transition sequence in §1.1.

```yaml
transitions:
  - {src: Start, tgt: Locked}
  - {src: Locked, evt: CoinInserted, tgt: Unlocked}
  - src: Unlocked
    evt: PersonPassed
    tgt: Locked
```

Normal loading MUST reject the legacy mapping keyed by source state and event. An explicit migration MAY convert that form to a sequence under the [assisted migration rules](SMAL_execution_semantics.md#118-assisted-migration).

### 11.2 Transition priorities

An ordinary transition MAY specify `priority` as a signed integer. Omission is equivalent to `0`. The language imposes no minimum or maximum. Validation MUST reject strings, floats and Booleans without coercion.

```yaml
transitions:
  - {src: Running, evt: Fault, priority: 10, tgt: Error}
  - {src: Running, evt: Stop, priority: -10, tgt: Idle}
```

Among competing enabled ordinary transitions, higher values win. At equal priority, the deepest source wins. A remaining tie is an ambiguity error. Priority never changes event order or promotes a fallback over an enabled ordinary transition. See [transition selection](SMAL_execution_semantics.md#4-transition-selection).

### 11.3 Transition guards

An ordinary transition MAY specify `guards` as a single named guard reference or an ordered sequence of references. The Pydantic model MUST normalize a single reference to a one-element list and an omitted field to an empty list. Each reference MUST resolve to a declared guard. Validation MUST reject inline expressions. Define compound Boolean expressions in the named guard declarations.

```yaml
transitions:
  - src: Idle
    evt: Start
    guards: IsEnabled
    tgt: Running
  - src: Paused
    evt: Resume
    guards: [IsEnabled, IsConnected]
    tgt: Running
```

An empty list evaluates to true. Combine references using logical AND in list order, stopping at the first false result after any individual negation. In the second transition, `IsConnected` runs only if `IsEnabled` returns true. See [evaluation order and short-circuiting](SMAL_execution_semantics.md#103-evaluation-order-and-short-circuiting).

### 11.4 Guard negation

A guard reference MAY be a mapping with exactly one key, `not`. Its value MUST be the name of a declared guard. This form is valid as the sole reference or as an item in a sequence. Validation MUST reject nested negation, sequences under `not` and additional keys.

```yaml
transitions:
  - src: Idle
    evt: Start
    guards: {not: IsFaulted}
    tgt: Running
  - src: Paused
    evt: Resume
    guards:
      - IsEnabled
      - not: IsFaulted
    tgt: Running
```

The second guard list can also be written as `guards: [IsEnabled, {not: IsFaulted}]`. Resume requires `IsEnabled` to return true and `IsFaulted` to return false. Negation inverts only the referenced guard’s Boolean result. Evaluation errors still fail the macrostep.

### 11.5 Fallback transitions

The optional Boolean field `fallback` defaults to `false`. A transition with `fallback: true` MUST omit both `guards` and `priority`, even an empty list or an explicit zero. Validation MUST reject multiple fallbacks for the same source and trigger. These rules apply to both event and completion transitions.

```yaml
transitions:
  - src: CheckStatus
    guards: IsHealthy
    tgt: Running
  - src: CheckStatus
    fallback: true
    tgt: Faulted
```

If `IsHealthy` returns false and no competing ordinary transition is enabled, the fallback selects `Faulted`. A guard evaluation error fails the macrostep. A fallback cannot resolve a tie between enabled ordinary transitions. See [transition selection](SMAL_execution_semantics.md#4-transition-selection).

## 12. Actions

### 12.1 Named actions and composition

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

### 12.2 Assignments

Each assignment MUST specify a `set` destination and exactly one of `value` or `expr`. Validation MUST reject assignments with both fields or neither field. The destination MUST begin with `context.` or `outputs.` and resolve to a writable declaration, even when the name is unique. Validation MUST reject unqualified destinations, unknown destinations and writes to read-only namespaces.

Use `value` for a literal scalar, sequence or structure mapping. Strings in `value` are literal text, even when they resemble expressions. Use `expr` for an expression string evaluated when the operation runs.

These actions use the declarations in §7.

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

Evaluate assignments in operation order using the current working values. The result MUST satisfy the destination type and constraints. Subsequent operations in the same region see the updated value. Expression references follow the [name resolution rules](SMAL_execution_semantics.md#104-name-resolution-and-namespaces).

## 13. Pure functions

The optional top-level `functions` sequence declares reusable computations. Each function MUST declare a unique `name`, an ordered `parameters` sequence, a `returns` type and a single expression string in `expr`. A function MAY include a `description`. Each parameter requires a `name` unique within the function and an explicit `type`. Use `parameters: []` for a function with no arguments.

```yaml
functions:
  - name: is_within_range
    description: Checks whether a reading falls within inclusive bounds.
    parameters:
      - name: reading
        type: int32
      - name: minimum
        type: int32
      - name: maximum
        type: int32
    returns: bool
    expr: reading >= minimum && reading <= maximum
```

Calls bind arguments in declaration order. For example, `is_within_range(5, 0, 10)` returns true. Parameters are immutable and local. Callers MUST pass runtime data explicitly. A function MAY use literals, constants, enum members and calls to built-ins or other pure functions. Validation MUST reject overloading, external bindings, direct or indirect recursion and incompatible signatures or results. See [user-defined functions](SMAL_execution_semantics.md#106-user-defined-functions).

## 14. Timers

### 14.1 Declarations and scope

Declare timers in the optional top-level `timers` sequence. Each timer requires a unique `name`, a `duration` and an `event` naming a declared expiration event. The optional Boolean `periodic` defaults to `false` for a one-shot timer. State-local timer declarations are invalid.

An optional `scope` MUST resolve to a simple or composite state using the full state path (§10.2). Entering that state starts the timer automatically. Exiting it cancels the timer. A transition between descendants that leaves the scoped composite active does not restart its timer. Without `scope`, the timer starts inactive and actions control its lifetime.

The following fragment assumes a state named `Starting`.

```yaml
events:
  - name: StartupTimeout
  - name: Heartbeat

timers:
  - name: startup_timeout
    duration: 5s
    event: StartupTimeout
    scope: Starting
  - name: heartbeat
    duration: 500ms
    event: Heartbeat
    periodic: true
```

Entering `Starting` starts only `startup_timeout`. Once an action starts `heartbeat`, leaving `Starting` has no effect on it. See [logical time](SMAL_execution_semantics.md#82-logical-time).

### 14.2 Duration literals

A timer duration MUST be a positive integer or decimal immediately followed by one case-sensitive unit suffix. Supported units are `ns` (nanoseconds), `us` (microseconds), `ms` (milliseconds), `s` (seconds), `min` (minutes) and `h` (hours). Reject zero, negative values, missing units and compound forms such as `1min30s`.

Parse the decimal digits exactly and normalize equivalent durations to the same value without binary floating-point rounding. For example, `1.5s` equals `1500ms`, and `0.25ms` equals `250us`. Parsing MUST preserve the exact interval independently of host tick resolution. Conversion to host ticks is a separate scheduling step.

### 14.3 Host tick conversion

The host supplies the duration of one tick. Runtime or code generation configuration selects the conversion policy. Conversion MUST preserve the authored duration and leave the manifest unchanged.

For a host with a `1ms` tick, the [logical time rules](SMAL_execution_semantics.md#82-logical-time) give the following results.

| Requested | Default (round up) | Strict |
|---|---|---|
| `250us` | 1 tick (`1ms`) | Reject |
| `1.1ms` | 2 ticks (`2ms`) | Reject |
| `1.5ms` | 2 ticks (`2ms`) | Reject |
| `10ms` | 10 ticks (`10ms`) | 10 ticks |

### 14.4 Timer operations

An action can control a timer by naming it in a dedicated operation. Each operation MUST reference a declared timer. Duration overrides and runtime duration expressions are invalid. Starting or restarting a timer uses its declared duration converted under §14.3.

```yaml
actions:
  - name: EnableHeartbeat
    operations:
      - start_timer: heartbeat
  - name: ResetHeartbeat
    operations:
      - restart_timer: heartbeat
  - name: DisableHeartbeat
    operations:
      - stop_timer: heartbeat
```

| Operation | Inactive timer | Active timer |
|---|---|---|
| `start_timer` | Start | Preserve the current deadline |
| `stop_timer` | Leave inactive | Cancel |
| `restart_timer` | Start | Set a new deadline from the current logical time |

For example, if `heartbeat` starts at 0ms with a 500ms period, starting it again at 200ms preserves the 500ms deadline. Restarting it at 200ms moves that deadline to 700ms.

### 14.5 Explicit control of scoped timers

Actions MAY start, stop or restart a scoped timer only while its owning state is active. This includes execution within active descendants. The scope check applies to every operation, even when the operation would otherwise leave the timer unchanged.

```yaml
actions:
  - name: ExtendStartupWindow
    operations:
      - restart_timer: startup_timeout
  - name: DisableStartupTimeout
    operations:
      - stop_timer: startup_timeout
```

For the timer in §14.1, stopping `startup_timeout` leaves it inactive until explicitly started or restarted, or until `Starting` is reentered. Exiting `Starting` always cancels the timer. Reentry starts a fresh interval.

Validation MUST reject an operation when its execution outside the owning state is statically provable. Otherwise, executing it outside scope MUST fail the macrostep under [the rollback rules](SMAL_execution_semantics.md#81-commit-and-failure).

### 14.6 Scoped timer lifecycle ordering

On entry, start each state’s scoped timers before running its entry actions. On exit, run the state’s exit actions while its scope is still active, then cancel all its scoped timers. Apply this sequence separately to each state, entering ancestors before descendants and exiting descendants before ancestors.

An entry action can therefore stop an automatically started timer. A timer restarted by an exit action is still cancelled when that state exits. An explicit self-transition cancels the old interval and starts a fresh one on reentry. An internal transition leaves timers unchanged unless its actions operate on them.

All timer changes remain provisional until the macrostep commits.

### 14.7 Fixed-rate periodic timers

A timer with `periodic: true` follows a fixed schedule. Starting or restarting it establishes the first deadline. Each subsequent scheduled deadline advances by one converted period from the preceding scheduled deadline. Processing delays do not shift the schedule.

For example, a 100ms timer started at 0ms has deadlines at 100ms, 200ms and 300ms. Processing the first expiration at 130ms leaves the second deadline at 200ms. An explicit restart at 130ms instead sets a fresh deadline at 230ms.

### 14.8 Missed periodic expirations

When a time update reaches or passes multiple deadlines for one periodic timer, SMAL dispatches one expiration event for that timer. The next deadline is the first scheduled deadline strictly after the update, unless the timer is cancelled or restarted. The [execution trace](SMAL_execution_semantics.md#82-logical-time) records the total expirations due and the number of additional expirations coalesced into that event.

For a 100ms timer started at 0ms, an update directly to 350ms covers the deadlines at 100ms, 200ms and 300ms. SMAL dispatches one event, records three elapsed expirations and two coalesced expirations, and schedules the next deadline at 400ms.

### 14.9 Expiration ordering

Process due timers by earliest outstanding deadline, breaking ties by declaration order in `timers`. A coalesced expiration uses its earliest outstanding deadline. Transition priorities do not affect this order.

Each expiration runs as a separate macrostep. Before each dispatch, verify that the original expiration is still pending. Skip it if an earlier macrostep cancelled or restarted the timer.

For example, suppose `heartbeat` precedes `watchdog` in the declaration sequence and both are due at 500ms. SMAL dispatches `Heartbeat` first. If handling it restarts `watchdog`, SMAL skips the old `WatchdogTimeout` expiration and preserves the new deadline.

### 14.10 External events and timer expirations

The host determines precedence by ordering its calls. External dispatch uses the current logical time. Only explicit time advancement processes due timers.

Suppose a timeout scoped to `Waiting` is due at 500ms and the host receives a response at that instant. Advancing time to 500ms first dispatches the timeout before the response. Dispatching the response first can exit `Waiting` and cancel the timeout before time advances. In the latter case, timers started by the response use the previous logical time.

### 14.11 Input snapshots for time advancement

For a machine with inputs, the host MUST supply one complete snapshot per time advance, even when no timer is due. Validate it before advancing logical time (§7.1). All expiration macrosteps in that call share the same immutable snapshot. Each macrostep sees the context and outputs committed by preceding macrosteps.

For example, if two timers expire during one call, both handlers read the same `inputs.temperature`. If the first handler commits a change to `context.retry_count`, the second handler sees the updated count.

### 14.12 Failed expiration recovery

If an expiration macrostep fails after time advances, logical time stays at the supplied timestamp. SMAL rolls back only the failed macrostep and returns control to the host. The failed expiration retains its original deadline. Later pending expirations remain pending. Earlier commits stand, and their effects are never replayed.

For example, suppose `Heartbeat` succeeds, `RetryConnection` fails and `UpdateDisplay` is still pending at 500ms. The host may explicitly advance time again to 500ms with a corrected snapshot. Processing resumes with `RetryConnection` under the usual ordering rules. SMAL never retries automatically.

### 14.13 Logical clock and rollover

Logical timestamps and deadlines use unsigned 64-bit ticks. The host supplies the tick resolution independently (§14.3). A platform adapter MAY extend a narrower hardware counter across rollovers before passing timestamps to SMAL. Hardware counter width and rollover handling belong outside the machine definition.

Equal timestamps are valid. Reject backward or out-of-range timestamps without changing the instance. Check deadline arithmetic for overflow, including periodic rescheduling. Report overflow and roll back the affected operation under [§8.2](SMAL_execution_semantics.md#82-logical-time). For example, at tick `2^64 - 3`, a delay of two ticks is valid. A delay of three ticks overflows.
