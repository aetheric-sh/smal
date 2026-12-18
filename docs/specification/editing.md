# Python authoring and editing

[Specification index](README.md) · Phase 1 draft

Load, validate, edit and save a machine through the proposed Pydantic API.

## Python library contract

The public authoring object is a Pydantic model. Each language version resolves to a compatible schema with typed nested models for states, events, transitions and other declarations. In Python, `name` corresponds to the YAML key `machine`. Serialization uses the external field names.

## Parsing and validation

All parsing entry points must complete the following checks before returning a machine.

1. Decode the document safely and retain source locations for diagnostics.
2. Check the language declaration before interpreting version-dependent fields. Follow [Language versioning and compatibility](versions.md) for unsupported and unversioned definitions.
3. Validate field types, required fields, bounds and allowed combinations with Pydantic. Prevent implicit coercions that change SMAL values.
4. Validate the whole definition. Resolve names, check references, enforce initial-state and hierarchy rules, type-check expressions and reject statically provable violations.
5. Return the validated authoring model. Preserve declared composite endpoints and other source-level choices. Compute execution-specific representations separately.

Workspace analysis may add checks and corrections. It cannot disable language requirements. Runtime-dependent failures and behavioral verification remain separate from parsing.

Diagnostics should identify the source file, field path, line and column when available, and a corrective explanation. For example, an unknown target in the second transition should identify `transitions[1].tgt` and the unresolved state name.

## Proposed API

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

Revalidate the entire machine before serialization or compilation, including changes to nested collections. A failed validation must leave an existing destination untouched. Reading a serialized machine must preserve its declared versions, behavior, metadata and extension data. See [YAML serialization modes](editing.md#yaml-serialization-modes).

## Mutation and transactional editing

The authoring model is mutable. Direct field assignments, including assignments on nested models, MUST validate the assigned field immediately. A rejected assignment leaves the previous value intact. Field validation alone cannot guarantee that references across the machine remain valid. In-place collection edits such as `append()` may bypass assignment validation. The whole-machine checks in [Proposed API](editing.md#proposed-api) still apply.

Use `machine.edit()` for coordinated changes. It yields an isolated working copy, including nested models and collections. Field validation remains active while references may temporarily be inconsistent. On normal exit, validate the entire draft under [Parsing and validation](editing.md#parsing-and-validation) and commit all changes to the original machine atomically. If the block raises an exception or validation fails, discard the draft, leave the original unchanged and propagate the error.

For example, rename `Locked` in the [turnstile example](format.md#turnstile-example) and update its transition endpoints in the same transaction.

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

## Source maps

Retain YAML source locations in a separate `machine.source_map`. A machine constructed from Python data MAY have no source map. Source metadata MUST be excluded from serialization and model equality.

Look up fields and collection elements by their current model paths, using zero-based sequence indexes. Each available location identifies the original filename when known, start line, start column, end line and end column. Return `None` when no reliable location exists.

```python
if machine.source_map is not None:
    location = machine.source_map.lookup("transitions[0].tgt")
    if location is not None:
        print(location.filename, location.line, location.column)
```

In [Turnstile example](format.md#turnstile-example) this lookup identifies the first transition’s target, `Locked`. After a reorder, a lookup MUST follow the element now at that index. Preserve accurate associations for unchanged data. If a new or modified field or a moved element cannot be mapped reliably, invalidate its location. Never reuse a previous occupant’s location based on its index alone.

A transaction MUST commit source map changes together with the edited machine. A discarded draft leaves the original source map unchanged.

### Source span coordinates

Lines and columns start at one. A span includes its start (`line`, `column`) and excludes its end (`end_line`, `end_column`). In `machine: Turnstile`, the value occupies the span from (1, 10) to (1, 19). Identical start and end positions mark an insertion point.

Count columns in Unicode code points in the original source. Each tab counts as one code point regardless of display width. CRLF counts as one line break. A span may cross lines. Editor integrations must convert both endpoints to the editor’s coordinate system.

## YAML serialization modes

Both `to_yaml()` and `to_file()` accept an optional `mode`. When omitted, machines loaded from YAML default to `preserve`. Machines constructed from Python data default to `canonical`. Both modes MUST revalidate the complete machine before serialization ([Proposed API](editing.md#proposed-api)) and preserve sequence order, declared versions, behavior, metadata and extension data.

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

## Canonical field ordering

In `canonical` mode, emit the top-level fields present in the document in the following order. Read each row from left to right, then proceed to the next row.

| Group | Fields |
|---|---|
| Identity and documentation | `smal`, `machine`, `version`, `description`, `documentation`, `metadata` |
| Types and constants | `types`, `constants` |
| Runtime data | `inputs`, `outputs`, `context` |
| Events, effects and time | `events`, `effects`, `timers` |
| Behavior | `functions`, `guards`, `actions` |
| State machine | `states`, `transitions` |
| Extensions | `extensions` |

For nested schema mappings, follow the field order defined by the selected language schema. Output order MUST be independent of input key order and Pydantic implementation details. Sort arbitrary mapping keys in `metadata` and `extensions` alphabetically at every depth.

Preserve every sequence in its original order, including declarations, regions, transitions, operations and lists inside metadata or extensions. Reordering declarations could change [automatic IDs](format.md#numeric-identifiers) or [timer precedence](timers.md#expiration-ordering).

## Canonical quoting

In `canonical` mode, choose scalar style by the field’s meaning. These rules do not restrict accepted source styles or override preservation mode.

| Value | Canonical style |
|---|---|
| Identifiers, state paths and type names | Plain when safe |
| Machine and language versions | Double-quoted |
| Literal strings, characters and single-line descriptions | Double-quoted, including `""` for empty text |
| Expressions | Single-quoted. Double any embedded apostrophe. |
| Duration and timestamp literals | Plain, including the unit suffix |
| Numbers and Booleans | Plain. Use lowercase `true` and `false`. |
| Multiline descriptions and documentation | Literal block scalar with the chomping indicator that preserves trailing newlines |

Use double quotes with YAML escapes when the preferred style would change the value or its type on reading. For example, quote an identifier that would otherwise resolve to a YAML null. Preserve backslashes literally inside single-quoted expressions.

```yaml
smal:
  language_version: "1.0.0"
machine: StatusMonitor
version: "2.0.0"
description: |-
  Monitor the reported status.
  Keep the last update time.

inputs:
  - name: status
    type: string<32>

context:
  - name: last_update
    type: timestamp
    default_value: 0ticks
  - name: separator
    type: char8
    default_value: "\t"

guards:
  - name: IsReady
    expr: 'inputs.status == "It''s ready"'
```

The guard expression contains one apostrophe after decoding. The description has no trailing newline. Use `|` for one trailing newline and `|+` to retain additional trailing newlines.

## Canonical layout

Apply these rules in `canonical` mode after selecting [field order](#canonical-field-ordering) and [scalar styles](#canonical-quoting).

- Indent each level with two spaces. Never indent with tabs.
- Use block style for nonempty mappings and sequences containing mappings or nested collections. Start each sequence item with `- `.
- For a nonempty sequence of single-line scalars, use flow style with a comma and one space between items when the entire rendered line fits within 100 characters. Count indentation, the key, punctuation, quotes and escapes. Otherwise use block style. A multiline scalar requires block layout for its sequence.
- Write empty sequences as `[]` and empty mappings as `{}`.
- Separate top-level sections with one blank line. Keep the header from `smal` through `metadata` together. Each subsequent top-level field starts a new section.
- Write UTF-8 without a byte order mark and use LF line endings. End the document with exactly one LF unless a final multiline scalar requires additional trailing line breaks to preserve its content.

```yaml
states:
  - name: Idle
  - name: Running

transitions:
  - src: Idle
    evt: Start
    guards: [IsEnabled, IsConnected]
    actions: [StartMotor, StartMonitoring]
    tgt: Running
  - src: Running
    evt: Stop
    actions: [StopMotor]
    tgt: Idle
```
