# SMAL execution semantics

These rules apply to validated [machines](language.md). Initialize the current state and every context variable from their declarations. Initialization emits no effects.

## Compile-time evaluation

Collect declarations and enum members before resolving constants. Check all references and report cycles with their dependency path. Evaluate constants in dependency order using exact arithmetic, then check each declared result and resolve bounds and initial values. Preserve typed values and source locations in the IR. Constants contribute no mutable storage, trace fields or additional configurations.

For verification, an integer contributes `max - min + 1` possible values using the resolved bounds. The counter has three possible configurations even though its single variable occupies eight bits.

## Dispatch

1. Accept one declared input at a time. An unknown input is an API error and leaves the machine unchanged.
2. Select transitions matching the current state and event. Evaluate guards against the current context. Logical `and` and `or` short-circuit from left to right. Guards are pure.
3. If none is enabled, return `refused` with unchanged state, unchanged context and no effects. Otherwise the verdict is `accepted`, even for a self-transition that changes nothing.
4. Evaluate **all** update expressions against the old context. Check each result against its destination domain. Stage the target state and updates together. Unassigned variables retain their values.
5. Evaluate action arguments against the **new** context and check them against the declared parameters in positional order. After all checks succeed, commit the staged configuration. Return it with the original verdict and immutable action records in call order. The host performs I/O separately and cannot reenter dispatch or mutate the configuration.

### Completion

A machine is complete exactly when its current state belongs to `final`. Entering a final state follows the usual transition rules, including committing updates and recording actions once. The triggering transition is accepted. Completion requires no extra verdict or stored flag.

After completion, every declared input returns `refused` with unchanged state and context and no effects. Unknown inputs remain API errors. Starting a new run requires reinitialization.

Check reachability and invariants for final states, and verify refusal behavior for every modeled input. Exclude final states from deadlock reports. A reachable nonfinal configuration that refuses every input is still a deadlock. Declaring final states does not guarantee eventual completion.

### Guard normalization

Resolve [named guards](language.md#named-and-inline-guards) to typed Boolean expressions before fallback normalization and overlap checks. Each reference behaves as if its definition were parenthesized at the use site. Preserve definition and use locations for diagnostics. Evaluate against the current pre-transition context on each dispatch. Named guards add no stored state.

Group transitions by source state and event. For ordinary guards `g1` through `gn`, replace the group's `else` with `not (g1 or ... or gn)` before producing canonical IR. Preserve the fallback's source location. The interpreter and backends evaluate the resulting Boolean guard like any other. In the [traffic light](../examples/traffic_light/traffic_light.smal), the fallback for `Red` and `advance` becomes `not (waiting and mode == idle)`. The guard for `request` plays no part.

Transition order never breaks ties. For each state and event, reject any pair of guards that can both hold for a valuation in the declared domains, even if that valuation is unreachable. Report the two source locations and a witness valuation.

A fallback cannot resolve overlapping ordinary guards. All guards see the context before updates. For example, to branch on the result of incrementing `count`, test `count + 1 == 10` and apply the increment on both branches. Dispatch never pauses at an intermediate decision node.

### Arithmetic and updates

Arithmetic uses mathematical integers, including intermediates. Infer intermediate ranges from effective bounds, exact constant values and applicable guards. A width change alone requires no explicit cast. For example, adding two unrestricted `uint8` operands yields 0–510. A guard `count < 255` makes `count + 1` safe to store in a full-range `uint8`.

Check the destination's effective bounds. For example, with `x = 2` in 0–2, `(x + 1) - 1` can be stored in `x`. Storing `x + 1` would exceed the bound. Reject provable out-of-range writes under an enabled guard during validation. Warn when safety is unresolved and check at runtime. Apply the same range policy to integer action arguments using their declared parameter bounds. A range error in any update or call aborts dispatch without committing state or delivering effects. Generated code must use safe intermediate representations or reject an unsupported range at generation time. Silent wrapping and saturation are forbidden.

For a simultaneous update `{x: y, y: x}` starting at `(2, 7)`, a subsequent action with arguments `[x, y]` observes `(7, 2)`.

## Static analysis limits

The validator starts with the declared domains of the variables used by a check. It computes conservative intervals for the guard and expression results. For a guard pair, a region where either guard is always false is safe to discard. Where both are always true, the lower endpoints supply a witness. Otherwise the validator splits a domain and checks both parts. Singleton domains give exact results. The same search checks out-of-bounds writes and arguments under the transition guard.

The Python API accepts `lower(machine, search_limit=10000)`. The limit counts regions visited per check. If a search runs out of budget, the validator reports one of two outcomes.

- `SMAL2106` blocks lowering because determinism is unresolved. Raising the budget may allow the check to finish.
- `SMAL2203` warns that an integer assignment or argument requires a runtime range check. Successful lowering with this warning gives no guarantee of range safety.

## Canonical IR

`MachineIR` uses declared names as stable identifiers. State, event and declaration tables use sorted names. Transitions are grouped by source and event with the fallback last. Omitted targets resolve to the source state. Constant references become typed literals and guard references carry definition and use locations. The IR retains effective domains and requested representations, simultaneous updates and ordered effect calls. Source spans and warnings are metadata and do not participate in IR equality.

## Exhaustive exploration

The checker starts from the initial configuration and traverses reachable configurations breadth first. A configuration is identified by its state and complete context. Emitted effects and the input history do not affect future dispatch. Check [invariants](language.md#invariants) on first processing each configuration, including final states. Attempt every event even if it has no transition. An accepted self-transition prevents deadlock.

The present language has no internal dispatch loop. Each input evaluates finitely many pure guards, selects at most one transition and performs a finite list of assignments and calls. Termination follows from this structure and acyclic expression dependencies. The queue extensions below will require additional runtime and verification checks.

The predecessor recorded on first discovery gives a shortest input path. An initial violation has an empty trace. A range failure includes the triggering input. A state proven unreachable after exhaustive search has no replay trace. The checker reports **PASS** only after processing all reachable configurations and inputs. A proven violation yields **FAIL**. Reaching an exploration limit without a violation yields **INCONCLUSIVE**, even if no problem has appeared so far.

## Reference traces

Start each file from a fresh machine and feed the rows in order. Each row records the input, verdict, complete post-dispatch state and context, and effects for that input alone. An effect is a list beginning with the action name followed by argument values.

| Trace | Behavior to preserve |
| --- | --- |
| [Review](../examples/review/trace.yaml) | Approval publishes once. Later attempts to change or repeat the decision are refused. |
| [Turnstile](../examples/turnstile/trace.yaml) | A locked push is refused. A coin unlocks before the beep. |
| [Counter](../examples/counter/trace.yaml) | Both boundaries refuse outward steps. Reset at zero still emits `display(0)`. |
| [Traffic light](../examples/traffic_light/trace.yaml) | A pedestrian request extends red by one advance. Without a request the next advance goes directly to green. |

## Planned M7 extensions

The following execution policy reserves behavior for future language extensions. The first release accepts only the fields in the language document.

- **Queues.** Start with empty pending and deferred FIFOs of separately declared fixed capacities. Process the external input directly. Append raised events to pending in declaration order. Drain pending before returning. Follow-up events contribute effects in processing order and never replace the original verdict.
- **Completion.** On entry to a final state, cancel timers and clear deferred events. Drain pending events as refusals without replay or new effects. Preserve the original input verdict.
- **Deferral.** When no transition is enabled and the current state defers the event, append it to deferred and report `deferred` for an original input. Otherwise apply ordinary refusal. After each state change, following any raises, move entries no longer deferred by the destination to the pending tail in original order. Retain the others in order. Reevaluate guards at delivery.
- **Timers.** Activation enables a modeled expiration input. Cancellation disables it. An eligible expiration clears activation before event processing. An inactive expiration is ineligible. Wall-clock scheduling belongs to the host.
- **Runtime limits.** Require a positive fixed event budget per dispatch, including the original input. Count each event removed for processing. If work remains after the last allowed event, report `dispatch_limit`. A full queue on insertion reports `queue_overflow`. Bound effect storage by the event budget times the maximum actions per transition. Stage changes in fixed storage and on any machine error return the pre-dispatch configuration, error and no effects.
- **Verification.** Check for repeated configurations before each internal delivery, including state, context, ordered queues, timer flags and any other data affecting the next step. Exclude emitted history and the watchdog counter so a self-raising cycle is visible. A cycle proves nontermination without the watchdog. A reachable cycle or machine error yields **FAIL**. Exhausting verifier time or memory before a conclusion yields **INCONCLUSIVE**. Only exhaustive success yields **PASS**.
