# SMAL roadmap

## Available today

- [Capture and replay](cli.md#replaying-a-trace) simulations, example traces and failing input sequences.
- Define [machines](language.md) with bounded context, constants, guards, simultaneous updates, ordered actions, invariants and final states.
- [Validate, simulate and explore](cli.md) a machine, render a Mermaid diagram or export a validation report.
- [Generate C11](cli.md#generating-c) with table, matrix or switch dispatch. Compare each strategy with the Python interpreter using [exhaustive verification](cli.md#verifying-generated-c).
- Use the [Python API](python.md) to inspect machines or [compose C templates](../src/smal/codegen/README.md#composing-c-templates).
- [Render custom Jinja templates](cli.md#custom-templates) with built-in macros and local helpers.

## Under consideration

These features have no scheduled release.

- Evaluate an interactive simulator for inspecting state and context between events.
- Support PlantUML, SVG and optional C debug hooks.
- Add internal events, deferral and timers in stages. Extend configuration bounds, snapshots and equivalence checks with each change.

## Proposed event semantics

These design notes describe future extensions. See [execution semantics](semantics.md) for current behavior.

- **Queues.** Start with empty pending and deferred FIFOs of separately declared fixed capacities. Process the external input directly. Append raised events to pending in declaration order. Drain pending before returning. Follow-up events contribute effects in processing order and never replace the original result.
- **Completion.** On entry to a final state, cancel timers and clear deferred events. Drain pending events as refusals without replay or new effects. Preserve the original input result.
- **Deferral.** When no transition is enabled and the current state defers the event, append it to deferred and report `deferred` for an original input. Otherwise apply ordinary refusal. After each state change, following any raises, move entries no longer deferred by the destination to the pending tail in original order. Retain the others in order. Reevaluate guards at delivery.
- **Timers.** Activation enables a modeled expiration input. Cancellation disables it. An eligible expiration clears activation before event processing. An inactive expiration is ineligible. Wall-clock scheduling belongs to the host.
- **Runtime limits.** Require a positive fixed event budget per dispatch, including the original input. Count each event removed for processing. If work remains after the last allowed event, report `dispatch_limit`. A full queue on insertion reports `queue_overflow`. Bound effect storage by the event budget times the maximum actions per transition. Stage changes in fixed storage and on any machine error return the pre-dispatch configuration, error and no effects.
- **Verification.** Check for repeated configurations before each internal delivery, including state, context, ordered queues, timer flags and any other data affecting the next step. Exclude emitted history and the watchdog counter so a self-raising cycle is visible. A cycle proves nontermination without the watchdog. A reachable cycle or machine error yields **FAIL**. Exhausting verifier time or memory before a conclusion yields **INCONCLUSIVE**. Only exhaustive success yields **PASS**.

## Longer-term ideas

- General liveness checks using cycle analysis and explicit fairness assumptions
- Equivalent-state warnings and optional minimization using Hopcroft's algorithm where applicable
- Consider choice and junction syntax if it simplifies real machines. Keep pseudostates out of the canonical IR. Require normalization to preserve guard timing, updates, ordered effects and results.
- Consider history and entry/exit points alongside hierarchical state machines.
- Consider fork and join semantics alongside asynchronous and parallel states.
- Cross-machine communication and cooperation
- Protocol mode with explicit communication channels
- C++ and Rust code generation
