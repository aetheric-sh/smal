# Machine files and identifiers

[Specification index](README.md) · Phase 1 draft

Start with a turnstile, then check YAML restrictions, names, IDs and metadata.

## Document format

Restricted YAML 1.2 is the sole serialization format for `.smal` files. Each file MUST contain exactly one UTF-8 document with a mapping at its root. Readers and writers MUST follow the restrictions in [Document rules](format.md#document-rules). Nested mappings describe individual objects. Sequences describe collections of declarations and ordered operations. Comments are allowed.

## Turnstile example

This complete machine starts locked. A coin unlocks it for one person. Follow the [expected trace](conformance.md#turnstile) to see how it handles extra coins.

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

## Document rules

- Require `smal.language_version`, `machine`, `version`, `states` and `transitions`. The language version selects the schema. The machine version identifies the developer’s revision.
- Use unique string keys at every mapping level. Reject duplicates before constructing a dictionary, including duplicates in metadata and extensions.
- Use lowercase `true` and `false` for Boolean literals. Treat identifiers such as `On`, `Off`, `Yes` and `No` as strings. Preserve numeric literal precision until SMAL type checking.
- Reject custom tags, anchors, aliases and merge keys. Loading a document never imports or executes source code.
- Top-level key order has no semantic significance. Preserve sequence order. Use sequences wherever operation order matters. Transition declaration order never breaks a priority tie.
- Reject unknown fields and unsupported features according to the declared language version. Allow open-ended data only at declared extension points.

## Identifier syntax

Each identifier MUST match `[A-Za-z][A-Za-z0-9_]*` in full. Names are case-sensitive and MUST be unique within the applicable namespace. Declarations MUST reject [reserved identifiers](#reserved-identifiers). In a qualified reference such as `context.motor_speed`, the dot separates identifiers. See [name resolution and namespaces](expressions.md#name-resolution-and-namespaces).

## Reserved identifiers

Compare each declared identifier against the following list for the selected language version. Matching is exact and case-sensitive. For example, `len` is reserved, `Len` is available, and `start` and `Start` are distinct.

| Category | Reserved names |
|---|---|
| Expression keywords and literals | `true`, `false`, `and`, `or`, `not`, `in`, `if`, `else` |
| [Namespaces](expressions.md#name-resolution-and-namespaces) | `inputs`, `outputs`, `context`, `constants`, `timers`, `states` |
| [Scalar types](types.md#type-categories) | `bool`, `int8`, `int16`, `int32`, `int64`, `uint8`, `uint16`, `uint32`, `uint64`, `float32`, `float64`, `byte`, `char8`, `duration`, `timestamp` |
| Composite types | `array`, `vector`, `string`, `struct` |
| [Built-in functions](expressions.md#minimal-built-in-library) | `len`, `capacity`, `fill`, `is_active`, `floor_div`, `ceil_div`, `mod`, `cast`, `wrap`, `saturate`, `round`, `floor`, `ceil`, `concat`, `substr`, `now` |

Schema keys alone do not reserve identifiers. For example, `context.version` is valid when declared. Backend-specific keywords are handled during [name generation](#generated-names). Generated enum member names follow the separate [enumeration rules](types.md#enumerations).

## Naming policies

Users and workspaces MAY enforce naming styles by declaration category through validation policies. Without an applicable style rule, any name meeting [Identifier syntax](format.md#identifier-syntax) is permitted. Policies cannot relax the language requirements or change name resolution.

| Declaration | Suggested style | Example |
|---|---|---|
| Machines, states, events, actions, guards, types and enum members | PascalCase | `MotorController` |
| Constants | UPPER_SNAKE_CASE | `MAX_SPEED` |
| Context variables, inputs, outputs and functions | snake_case | `motor_speed` |

## Generated names

Backends MAY transform names for the target language without modifying the authored identifiers. If distinct declarations map to the same generated identifier in a target scope, compilation MUST report the collision and identify the conflicting declarations. For example, a backend that uppercases state names could map both `Idle` and `IDLE` to `IDLE`.

## Numeric identifiers

States, events, actions, guards and effects MAY declare an explicit `id`. Each category has its own machine-wide ID space. Explicit IDs MUST be positive integers unique within that category. Zero denotes the absence of an identifier. These rules do not apply to enumeration member values.

Resolve each category independently. First reserve all explicit IDs, rejecting duplicates. Then visit declarations without IDs in declaration order, assigning each the lowest unused positive integer. Explicit IDs remain unchanged. Workspace policies MAY require explicit IDs.

For states, reserve explicit IDs at every depth before assigning any implicit ID. Traverse the root `states` sequence in depth-first preorder. Visit each state before its descendants, even when the state has an explicit ID. Follow `substates` in declaration order. For a concurrent composite, traverse each region’s entire `states` sequence in `regions` order before moving to the next region. Pseudostates share the state ID space. Regions consume no state IDs.

Implicit IDs can change when declarations are inserted, removed or reordered. Use explicit IDs when firmware, communication protocols or stored traces depend on stable values.

## Machine identity and documentation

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
| `smal` | Yes | Language declaration under [Document rules](format.md#document-rules) |
| `machine` | Yes | Machine identifier under [Identifier syntax](format.md#identifier-syntax) |
| `version` | Yes | Semantic version of the machine revision |
| `description` | No | Single-line or multiline text that may contain Markdown |
| `documentation` | No | Structured documentation mapping |
| `metadata` | No | Application-defined mapping of declarative data |
| `extensions` | No | Mapping of provider-qualified names to tool or plugin configuration |

The optional fields of `documentation` are `authors` (a sequence of records with a required `name` and optional `email`), `license` and `repository` (strings), and `tags` (a sequence of strings). Author names and tags are text, independent of identifier rules.

Descriptions, documentation and metadata MUST NOT affect execution. Generator settings belong under the corresponding extension key. For example, the C header guard belongs at `extensions["smal.codegen.c"].header_guard`. The dots in the provider-qualified key are part of a single YAML key.

Serialization MUST preserve metadata and extension data, including entries for unavailable providers. Extensions follow the [language extension rules](versions.md#forward-compatibility-and-extension-points).
