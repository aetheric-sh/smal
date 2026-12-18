# Consistency audit

[Specification index](README.md) · Phase 1 review

[Named guard declarations](transitions.md#named-guard-declarations) now require explicit Boolean expressions. [Guard access](transitions.md#guard-access) includes outputs and active state queries. [Legacy guards without expressions](versions.md#legacy-guards-without-expressions) require review of each proposed input or a replacement expression.

## Scope and sources

| Original material | Where to look now |
|---|---|
| [Machine definition](../SMAL_machine_definition.md), sections 1–4 | [File format](format.md) and [Python editing](editing.md) |
| Machine definition, sections 5–9 | [Declarations](data.md), [types](types.md) and [effects](actions.md#effects) |
| Machine definition, sections 10–14 | [States](states.md), [transitions](transitions.md), [actions](actions.md), [functions](expressions.md#function-declarations) and [timers](timers.md) |
| [Execution semantics](../SMAL_execution_semantics.md), sections 1–8 | [Lifecycle](execution.md), [selection](transitions.md#transition-selection), [regional execution](states.md#regional-execution) and [host clock](clock.md) |
| Execution semantics, sections 9–11 | [Types](types.md), [arithmetic](numbers.md), [expressions](expressions.md) and [compatibility](versions.md) |
| [Working notes](../SMAL_language_specification.md) | [Conformance scenarios](conformance.md). Historical implementation observations remain in the original. |
| [Open decisions](../SMAL_execution_semantics.md#12-open-decisions) and the working review checklist | Outstanding questions below, grouped by the implementation they affect. |

The audit used the authoring draft for YAML and Python syntax, the execution draft for observable behavior, and the working notes for scenarios and missing context. The three originals remain unchanged.

## Corrections in this edition

| Finding | Resolution |
|---|---|
| The range function used `&&`, which the operator table excludes. | The [function example](expressions.md#function-declarations) uses `and`. |
| A spelling diagnostic recommended singular `guard`. | The [versioning example](versions.md#forward-compatibility-and-extension-points) suggests the declared field `guards`. |
| Some runtime examples omitted required namespaces. | The [short-circuit example](expressions.md#evaluation-order-and-short-circuiting) uses `inputs.d`. The [counter](numbers.md#integer-arithmetic-and-promotion) and [structure](types.md#structures) examples use `context.`. |
| The compatibility draft allowed opaque extension preservation while the file contract required it. | [Unknown providers](versions.md#forward-compatibility-and-extension-points) can remain unloaded. Serialization must retain the data. |
| The working checklist still asked how to order regions and handle missing samples. | [Region declaration order](states.md#regional-execution) and [snapshot validation](execution.md#run-to-completion-dispatch) already settle these points. |
| The cycle scenario ended its trace in B without specifying committed state. | The [failure scenario](conformance.md#lifecycle-and-failure) distinguishes the last provisional visit from rollback to A. |
| Omitted transition fields and entry event ordering were scattered across drafts. | The [transition field table](transitions.md#transition-fields) links the syntax to dispatch order. |

[Sequential composites](states.md#state-declarations-and-nesting) require exactly one direct initial child, including when all incoming transitions target descendants.

The [reserved set](format.md#reserved-identifiers) is defined. Runtime names are [unique within each section](data.md#inputs-outputs-and-context). [State and region names](states.md#state-names-and-references) require sibling uniqueness only. [State IDs](format.md#numeric-identifiers) follow depth-first preorder after explicit IDs are reserved.

[Conditional result types](expressions.md#conditional-result-types), [shift bounds](numbers.md#bitwise-shifts) and [mixed floating-point promotion](numbers.md#mixed-floating-point-promotion) are defined.

[Explicit conversions](numbers.md#explicit-conversion-syntax) and [type-preserving rounding](numbers.md#floating-point-to-integer-conversion) are defined. [Casts to floating-point types](numbers.md#conversion-to-floating-point-types) round to nearest, ties to even. [Vector operations](actions.md#vector-operations) support [computed indices](expressions.md#collection-indexing). [ASCII characters](types.md#ascii-characters) are defined. [String indexing](types.md#string-indexing) permits length-preserving replacement. [String assignment](types.md#string-assignment) checks actual length when fit is uncertain. [String comparisons](types.md#string-comparisons) use ASCII ordering. [Substring extraction](types.md#substring-extraction) uses a start and count. [Bytes](types.md#bytes) support bitwise operations and shifts. [Time arithmetic](types.md#duration-and-timestamp-arithmetic) is defined. Durations use unsigned 64-bit ticks. [Duration literals](types.md#duration-literals) support constants, defaults and expressions. [Timestamp initialization](types.md#timestamp-initialization) uses tick literals and an explicit constructor. Guards and actions read logical time through [`now()`](clock.md#reading-logical-time).

[Startup time](clock.md#clock-initialization) defaults to zero and may be supplied by the host.

[Explicit graceful shutdown](execution.md#completion-and-shutdown) requires fresh inputs when declared. Root completion reuses the current snapshot. Immediate termination requires none.

**Enums.** The [generated count](types.md#generated-count) is a compile-time integer. [Zero-valued flags](types.md#zero-valued-flags) permit one explicit name or generated null. [Automatic flag numbering](types.md#automatic-flag-numbering) reserves explicit bits first and fills the lowest available bits.
**Editing.** [Canonical field ordering](editing.md#canonical-field-ordering), [quoting](editing.md#canonical-quoting) and [layout](editing.md#canonical-layout) are defined. [Source spans](editing.md#source-span-coordinates) use one-based Unicode code point positions with exclusive ends. [Preserving source](editing.md#yaml-serialization-modes) requires retaining more information than field locations alone.

[Inherited fallbacks](transitions.md#transition-selection) use the deepest applicable source on an active path when no competing ordinary transition is enabled.

[Ancestor and regional conflicts](transitions.md#ancestor-and-regional-conflicts) use priority and depth for selection, then region declaration order for execution.

[Concurrent timer operations](timers.md#concurrent-timer-operations) conflict when different regions explicitly write the same timer in one microstep, including identical requests.

[Completed composites](execution.md#completed-composites) stay active when no completion transition is enabled.

[Fork branches](states.md#fork-execution) execute unconditionally in region order and may carry ordered actions.

[Waiting regions](states.md#waiting-regions) suspend local processing after arrival. The enclosing composite and its ancestors remain eligible for event handling.

## Compatibility and release work

- [Pre-1.0 releases](versions.md#experimental-releases-before-10) allow breaking changes at any increment. [Prereleases](versions.md#prerelease-identifiers) require exact tooling support. Define how build metadata affects language version identity.
- Specify [generated runtime compatibility](versions.md#generated-artifacts-and-shared-project-runtime), definition fingerprint inputs and fingerprint format.
- Define [migration](versions.md#assisted-migration) for opaque actions. Require manual review wherever the original behavior cannot be inferred.

## Verification boundaries

Document queue capacities and environmental assumptions before claiming timing or liveness guarantees.

The documentation checks cover local links and headings, Markdown table structure, duplicate YAML keys, YAML parsing, Python syntax and the turnstile’s ordered event trace. These checks do not establish full restricted YAML 1.2 compliance or backend conformance. The [scenario tables](conformance.md) describe expected outcomes for future executable fixtures.
