# SMAL language specification

**Phase 1 design draft** · Start with the [turnstile example](format.md#turnstile-example) or follow its [expected trace](conformance.md#turnstile).

The documents describe the intended language and proposed Python API. Current tools may implement only part of this contract. Example language versions are illustrative. YAML blocks are fragments unless identified as complete machines.

**MUST** and imperative instructions express requirements. **MUST NOT** prohibits behavior. **MAY** marks an option. Operation names describe behavior across programming languages.

## Write a machine

- [Machine files and identifiers](format.md) — Start with a turnstile, then check YAML restrictions, names, IDs and metadata.
- [Python authoring and editing](editing.md) — Load, validate, edit and save a machine through the proposed Pydantic API.
- [Data declarations and events](data.md) — Declare types, constants, runtime data and the events a machine accepts.
- [State hierarchy and concurrency](states.md) — Model nested states, concurrent regions, routing and synchronization.
- [Transitions and selection](transitions.md) — Choose a trigger, condition and destination, then resolve competing transitions.
- [Actions and effects](actions.md) — Compose named actions, update values and request host effects.
- [Timer declarations and scheduling](timers.md) — Declare and control timers, convert durations and follow the host clock contract.

## Run a machine

- [Execution and lifecycle](execution.md) — Follow an instance from initialization through dispatch, commit, failure and shutdown.
- [Host clock and expiration dispatch](clock.md) — Integrate a monotonic clock and handle delayed, simultaneous or failed expirations.

## Check values and calculations

- [Types and constraints](types.md) — Check representations, collections, enumeration membership and value constraints.
- [Conversions and arithmetic](numbers.md) — Determine integer promotion, division, overflow and floating-point behavior.
- [Expressions and pure functions](expressions.md) — Resolve names, apply precedence and evaluate built-ins and declared functions.

## Compatibility and verification

- [Language versions and compatibility](versions.md) — Select a language version, migrate files and check workspace, plugin and runtime compatibility.
- [Conformance scenarios](conformance.md) — Compare expected traces, ordering and rollback across implementations.
- [Consistency audit](audit.md) — Review corrections, open decisions and verification coverage.

## Reference drafts

The original [authoring draft](../SMAL_machine_definition.md), [execution draft](../SMAL_execution_semantics.md) and [working notes](../SMAL_language_specification.md) remain available for comparison. See the [development roadmap](../../todo/state-machine-roadmap.md) for implementation work.
