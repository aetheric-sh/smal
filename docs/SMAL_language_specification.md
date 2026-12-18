# SMAL execution semantics

**Phase 1 working draft.** This document proposes a deterministic subset for the [state machine roadmap](../todo/state-machine-roadmap.md). It describes how an interpreter, verifier and firmware runtime should agree. The draft does not change which files SMAL accepts today.

## Existing behavior and gaps

| Evidence | Implication for execution |
|---|---|
| [Machine](../src/smal/schemas/machine.py) normalizes shorthand and redirects composite endpoints to initial substates. | Retain original endpoints for diagnostics. Redirection alone does not establish inherited transitions. |
| [Transition](../src/smal/schemas/transition.py) defines omitted events as completion triggers and omitted targets as internal transitions. | Internal transitions require an event and cannot specify a target entry event. |
| [Action](../src/smal/schemas/action.py) orders assignments. `Machine.enumerate_paths` evaluates guards and assignments but skips internal edges and stops at cycles. | Use path enumeration for analysis. It cannot serve as the execution loop. |
| The [C table](../src/smal/codegen/macros/c/c_machine_state_transition_table.j2) emits guard conjunctions, actions, target and entry event, but no explicit `is_else` flag. | Preserve fallback semantics before using the table for conformance tests. An unconditional row cannot distinguish a fallback from an always-enabled transition. |

## Proposed first execution profile

A machine has a unique root initial state. Its active configuration contains the active leaves and their enclosing composite states. Without concurrent regions, a running machine has one active leaf. Allow declared events, pure expression guards and ordered context assignments. Reject execution of unsupported features with a diagnostic identifying the construct. Structural validation and diagramming can still support a broader set.

A **microstep** takes one transition or a jointly committed set of independent regional transitions. A **macrostep** processes startup, one external event or a graceful host shutdown, including resulting automatic work. A stable machine has no pending entry events or completion checks. Compare scenario expectations at stable boundaries unless the requirement explicitly names a microstep.

### Atomic macrosteps

**Agreed for Phase 1 — roll back the entire macrostep on failure.** Each successful microstep commits to a working configuration visible to later microsteps in the same macrostep. Only successful completion of the macrostep publishes the resulting configuration, outputs and any effects eligible for delivery under the [termination rules](#completion-and-termination) to the host.

On failure, restore the active configuration across all regions, join progress, context, outputs and internal queue to their pre-dispatch values. Discard all effects requested during the macrostep. Keep the diagnostic trace, marking intermediate changes as rolled back. Failed startup restores the initialized configuration.

### Initialization and startup

**Agreed for Phase 1 — separate initialization and startup.** Each instance owns independent state. Lifecycle operations return structured results.

- `init()` prepares instance storage, applies declared context and output defaults, and clears queues, effects and timers. It enters no state and executes no actions. The host may configure dependencies and scheduler hooks before startup.
- `start()` takes the initial input snapshot and executes startup as one atomic macrostep. Success leaves the machine running or already finished. Failure returns a diagnostic and leaves the instance initialized, ready for an explicit retry.
- Reject dispatch before startup and reject a second start while running. Neither operation changes the instance.
- `reset()` restores declared defaults, clears pending events, effects and timers, and returns the instance to initialized status. Restart requires an explicit `start()`.

### Startup and dispatch

**Agreed for Phase 1 — run-to-completion with internal event priority.** Dispatch is synchronous and non-preemptive. Finish the current transition, then resolve completion transitions, then drain internal events in FIFO order before accepting another external event. Transition priorities only select among candidates for the current trigger. They never reorder events or interrupt execution.

The host buffers external events that arrive during dispatch. A successful dispatch returns only when the machine is stable or finished. Process automatic work iteratively within the configured budget. Exceeding the budget fails the macrostep.

1. On startup, enter the root initial state using the initialized context and an empty internal event queue.
2. On each entry, append any `tgt_entry_evt` to the internal FIFO queue. Check for completion at startup and after every successful transition, including an internal transition. Finish the completion chain before consuming any queued event.
3. If no completion fires, dispatch the oldest internal event against the current state. Repeat until stable. Entry events therefore reach the state active after completion, which may differ from the originally entered state.
4. Accept one external event only when stable. Consume it once and finish all resulting work before accepting another. Reentrant dispatch is an error. The caller owns buffering of external input.
5. A declared event with no enabled transition is consumed and traced as unhandled. State and context remain unchanged. An unhandled event does not trigger a completion check. An undeclared event is an input error.
6. Entering a root final or a terminal at any depth ends execution. Trace and discard pending events and reject further input. A root initial state that cannot progress is a startup error.

### Completion and termination

**Agreed for Phase 1 — distinct graceful and immediate termination.** The host calls `stop()` or `terminate()` at a dispatch boundary. Neither operation interrupts an executing macrostep.

| Trigger | Scope and exit behavior |
|---|---|
| Nested `final` | Complete the enclosing region or composite. Other active regions continue. |
| Root `final` | Finish normally after executing applicable exit actions. |
| Host `stop()` | Perform a graceful shutdown as an atomic macrostep. Exit active states from innermost to outermost. If an exit action fails, roll back shutdown and report failure. |
| `terminal` at any depth | End the entire machine upon entry. Run no additional exit actions. |
| Host `terminate()` | End the entire machine immediately at the boundary without executing exit actions. |

On successful machine-wide shutdown, cancel all logical timers and any scheduled wakeup, trace and discard pending events, and preserve the resulting context for inspection. Reject further events until the host calls `reset()` followed by `start()`.

**Agreed for Phase 1 — preserve current outputs.** Shutdown performs no automatic output writes. Graceful shutdown preserves the values resulting from successful exit actions. Immediate termination preserves the values in effect at termination. The host decides how to handle physical outputs. An explicit `reset()` restores declared defaults.

**Agreed for Phase 1 — pending effects depend on termination type.** Successful root `final` and `stop()` deliver all pending effects in emission order, including those from exit actions. Entering `terminal` or calling `terminate()` discards all pending effects across all regions. If shutdown fails, macrostep rollback discards its effects. Record each emission and its delivery or discard in the trace. Shutdown cannot retract effects already delivered to the host.

### Transition selection

**Agreed for Phase 1 — strict determinism with optional explicit priorities.** An ordinary transition may declare a numeric `priority`. Omitting it gives priority `0`. Higher values take precedence. This language rule applies to event and completion transitions in every workspace. Declaration order never breaks ties.

The current transition schema does not implement `priority`. Existing tools may silently ignore it.

For an event, collect matching transitions from each active leaf and its ancestors. Consider a shared ancestor transition only once. Apply the following rules to competing candidates. Independent regional transitions can both fire. Completion is a separate trigger. Evaluate all ordinary candidates against the same pre-transition context. Use the same input snapshot for all candidates.

| Enabled ordinary candidates | Result |
|---|---|
| A unique highest priority | Take that transition. Ties at lower priorities have no effect. |
| A tie at the highest priority across source depths | Keep only candidates from the deepest source. Take the sole remaining transition if unique. |
| Multiple candidates remain at the winning priority and depth | Report ambiguity with the tied transition identifiers and priority before running any actions. |
| None | Take the sole `fallback: true` candidate if present. Otherwise no transition fires. |

A fallback MUST omit `guards` and `priority`. Fallbacks do not participate in priority comparisons. A fallback cannot resolve an ambiguity.

Reject multiple fallbacks for one source and trigger before execution.

### State hierarchy and inheritance

**Agreed for Phase 1 — priority first, then hierarchical specificity.** Resolve inherited event transitions along each active path on every dispatch. A higher-priority ancestor can override a child. At equal priority, an enabled child wins. A disabled child never masks an enabled ancestor. Even a child fallback must wait until all ordinary candidates along the path have been ruled out.

- Preserve declared composite sources in the executable representation. The current schema redirects them to initial substates, which would restrict inherited behavior to the wrong source.
- Entering a composite as the target follows its initial substate. When targeting a descendant directly, enter required ancestors from outermost to innermost along the specified path, bypassing their default initial branches.
- Exit active descendants before exiting their parent. For a transition between sibling states, their shared parent remains active.
- Reaching a nested final completes its enclosing composite in the single-region profile. Evaluate the composite’s completion transitions before dispatching queued events.

### Concurrent regions

**Agreed for Phase 1 — logical concurrency with deterministic sequential execution.** A composite may contain multiple simultaneously active regions. One thread can execute all regions. The current schema does not yet implement explicit regions.

1. Broadcast each dispatched event to all active regions. An event is unhandled only if no region or enclosing state handles it.
2. Evaluate guards against the same committed context and input snapshot. Select independent transitions together. A transition that exits a composite conflicts with transitions inside that composite.
3. Execute selected transitions sequentially in deterministic region order. Each region sees its own staged writes and the shared starting values for other regions’ data. Preserve action order within each region and emission order across regions.
4. Reject concurrent writes to the same context variable or output, even when the values agree. A conflict or action failure rolls back the entire macrostep across all regions. Identify the conflicting regions and destination in the diagnostic.
5. Commit successful regions together. Evaluate completion against the new configuration after the joint commit, before processing queued events.

A fork activates its participating regions in the same macrostep. A join proceeds once all required participants have arrived. Record arrivals in the enclosing configuration so the join itself remains transient. Require the model to identify the participating regions for each fork and join. A composite completes when all required regions reach final states. Exiting the composite deactivates all its regions.

**Separate feature — machine composition.** Independently instantiated machines communicate via explicit event interfaces. Each owns its context and dispatch cycle. Regional broadcast and joint commit apply within one machine. Inter-machine delivery and scheduling require a separate contract.

### Pseudostates

**Agreed for Phase 1 — transient pseudostates.** Resolve routing within the current macrostep before dispatching another event. A pseudostate may appear in a trace but cannot remain active waiting for input. If routing requires a successor and none is enabled, fail with the pseudostate and incoming transition identified. Completion and termination are intentional stopping conditions.

| Kind | Execution rule |
|---|---|
| `initial` | Require exactly one unconditional outgoing completion transition. |
| `decision` | Select an outgoing completion transition using the latest committed context, including effects of incoming assignments. |
| `junction` | Select the entire path through consecutive junctions before executing the incoming transition’s actions. Use the context at the start of that path for every junction guard. Then execute actions in path order. |
| `entry` | Route into a composite through its named entry point. |
| `exit` | Route out of a composite through its named exit point. |
| `final` | Complete the enclosing region or composite. At the root, finish the machine. |
| `terminal` | Immediately finish the entire machine at any depth. |
| `error` | Reserved for future recovery semantics. Execution errors do not route to this pseudostate in Phase 1. |

Apply the usual priority, ambiguity and fallback rules at each branch. Junction path selection is an exception to evaluating guards after each preceding action. Bound path selection by the automatic-work budget so a junction cycle cannot loop indefinitely. A compiler may eliminate routing nodes if it preserves behavior, diagnostics and traceability.

### Guard evaluation and external inputs

**Agreed for Phase 1 — declarative guards with external inputs.** Guards are side-effect-free Boolean expressions over typed inputs, context, constants and enum members. The host reads hardware and supplies one immutable input snapshot at startup, one per external dispatch and one per time advance. Completion transitions and internal events reuse that snapshot through the end of the macrostep.

Each selection reads the context committed by the previous successful microstep. All competing guards see the same values. Apply negation to individual references and combine them with logical AND. An empty guard list is true. A guard evaluation error fails the macrostep before any candidate runs, including the fallback.

The current [guard schema](../src/smal/schemas/guard.py) allows a named guard without an expression. Such a guard represents unknown behavior in path analysis. For execution under this profile, express the observation as a declared input and reference it in a guard expression. The current machine schema does not yet implement the proposed `inputs` field.

### Action execution and context mutation

**Agreed for Phase 1 — declarative assignments and emitted effects.** Actions may update internal context, set persistent outputs and emit ordered requests for the host. Inputs and constants are read-only. The host performs external operations and reports their results through later events or input snapshots.

An output represents a requested value that persists until changed. Each emission adds one distinct request, even when two requests are identical. Effects are separate from the internal event queue. The current action schema supports `sets`. The proposed `outputs` and `emit` fields are pending implementation.

- Execute transition actions in list order. Within each action, evaluate assignments in declaration order. Later expressions see earlier writes. Check each result against its destination type.
- Stage context writes, output changes and effects together. Apply them to the working configuration only when the entire microstep succeeds. Report the failing action or expression on error.
- At a successful macrostep boundary, return the current outputs and, unless termination was immediate, accumulated effects in emission order. Start the next macrostep with an empty effect list. The host controls delivery to hardware.

### Transition behavior and execution limits

**Agreed for Phase 1 — evaluate completion after every successful transition.** Use the committed context and the current macrostep’s input snapshot. Completion transitions require a target and follow the same priority, ambiguity and fallback rules as event-triggered transitions.

- An internal transition commits its actions without exiting or re-entering the active state. Check completion in that same state.
- A self-transition explicitly targets its source. Exit and re-enter the state before checking completion.
- If entry and exit hooks are introduced, the proposed order is source exit, transition actions, target entry. The current state schema has no such hooks. External effects cannot be assumed reversible.
- Require a positive, explicit automatic-work budget in conformance fixtures. Count completion transitions and internal event dispatches, including unhandled events. If more work is required after the budget is exhausted, stop with a limit diagnostic and the trace so far. Exhausting a bound does not prove an infinite loop.

### Timing and scheduling

**Agreed for Phase 1 — host-driven logical time with optional deadline scheduling hooks.** SMAL owns declarative timers, duration conversion, activation, cancellation, periodic behavior and expiration events. The host supplies nondecreasing unsigned 64-bit ticks and controls physical wakeups. Optional platform adapters extend hardware counters across rollover. Tick resolution is independent of counter width. A simulator can supply virtual time through the same interface.

The host declares its tick duration. Runtime or code generation configuration defaults to rounding durations up to whole ticks. Strict mode requires exact representation. See [logical time](SMAL_execution_semantics.md#82-logical-time).

Periodic timers use fixed-rate scheduling. Each successive scheduled deadline equals the previous scheduled deadline plus the period converted to host ticks. Late processing preserves the schedule. An explicit restart establishes a new schedule from the current logical time.

Order due timers by earliest outstanding deadline and then by declaration order. Each expiration runs in its own macrostep. Recheck each pending expiration before dispatch and skip it if an earlier macrostep cancelled or restarted its timer.

Coalesce all expirations due for each periodic timer into one event per time update. Record the elapsed and coalesced counts in the trace and calculate the next future deadline directly under [§8.2](SMAL_execution_semantics.md#82-logical-time).

For machines with timers, the generated runtime provides two operations. The names below illustrate the proposed C interface.

- `advance_time(machine, now, inputs)` validates a complete snapshot before updating logical time, even when no timer is due. Omit `inputs` for machines without inputs. All expiration macrosteps in the call share that immutable snapshot and see prior committed context and output changes. Expirations cannot interrupt a macrostep.
- `next_deadline(machine, &deadline)` reports the earliest active absolute deadline in the host clock’s units, or indicates that no timer is active.

Host calls run serially. External dispatch leaves logical time unchanged. A successful time advance processes all applicable due expirations before returning. Call order determines precedence and MUST be preserved in simulation and replay.

A failed expiration stops the time advance. Preserve the supplied logical time and earlier commits, restore the failed expiration’s original deadline and leave subsequent expirations pending. Report the timer, event and cause. The host may explicitly retry at the same timestamp with corrected inputs.

A polling host needs no callbacks. A host that sleeps between events may register `schedule_wakeup(context, deadline)` and `cancel_wakeup(context)`. Scheduling replaces the previous wakeup. The host needs only one pending wakeup for the machine, regardless of timer count. On wakeup, the host supplies the actual current time from its normal dispatch context. SMAL checks which timers are due. An early or stale wakeup alone cannot trigger an expiration.

Stage timer changes with other machine state. Enter states from outermost to innermost, starting each state’s scoped timers before its entry actions. Exit states from innermost to outermost, keeping each scope active through its exit actions and cancelling its timers immediately afterward. Unscoped timers start inactive and are controlled by actions. After a successful macrostep, update the wakeup if the earliest deadline changed, or cancel it if no timers remain. A failed macrostep restores the prior logical timer configuration and publishes no scheduling changes. Host time continues advancing independently. Generate no timer storage or scheduling work for machines without timers.

### Execution errors

**Agreed for Phase 1 — fail immediately and return control to the host.** On an execution error, abort the failing microstep and roll back the entire macrostep. Stop processing events and return a failed status, the trace so far and a diagnostic identifying the cause and location. The machine does not retry or enter a recovery handler. The host is responsible for recovery.

Definition errors prevent execution. Model anticipated environmental faults, such as a disconnected sensor, as ordinary events or inputs so the machine can respond through its declared transitions.

### Observable results

Record the host input snapshot once per macrostep for replay. Record the event or completion trigger, source, selected transition, ordered actions, context and output changes, emitted effects, target and queued events for each microstep. Include region identifiers and joint commit boundaries for concurrent execution. Record unhandled inputs and failures separately. Return the resulting active configuration, context and status (stable, finished or failed). Diagram visibility has no effect on selection.

## Review examples

The [turnstile](../examples/machine.smal) provides a baseline. Apply the rows in order.

| Input | Expected trace | Stable state |
|---|---|---|
| Initialization | Apply defaults without executing transitions | No active state |
| Startup | Enter Start, then take completion to Locked | Locked |
| PersonPassed | Unhandled | Locked |
| CoinInserted | Locked → Unlocked | Unlocked |
| CoinInserted | Unhandled | Unlocked |
| PersonPassed | Unlocked → Locked | Locked |

Additional cases for the shared conformance fixtures. Unless otherwise specified, competing transitions have the same source.

| Setup | Expected result |
|---|---|
| Two true guards with omitted priorities and one fallback for the same event | Ambiguity at priority 0 before any write |
| Enabled priorities 10, 10 and 100 in any order | The transition at 100 wins |
| Enabled priorities 100, 100 and 10 with a fallback | Report the two transitions at 100 before any write |
| Disabled transition at 100 and enabled transition with omitted priority | The transition at 0 wins |
| A sensor changes during dispatch | Internal events still read the original sample. The next external dispatch uses its own snapshot |
| A transition sets `ready` to true and enters B | B’s completion guard sees the updated context and the original inputs |
| A guard evaluation fails with a fallback available | Fail before executing any action or fallback |
| All ordinary guards false | Sole fallback runs |
| In Counting, an internal Increment raises the counter from 9 to 10. A completion transition to Complete requires a count of 10 | Check completion without re-entering Counting. Reach Complete in the same macrostep |
| A new input snapshot would enable completion, but the dispatched event is unhandled | Trace the unhandled event and stay in the current state without checking completion |
| Internal event handler increments `x` from 0, then assigns `y = x` | Both become 1 without re-entry |
| Set an output and emit a notification, then process an unhandled event in the next macrostep | The output persists. The notification appears only in the first result |
| On Tick, A increments x from 1 to 2 while B copies x into y | Both transitions commit together with x = 2 and y = 1 |
| A and B both set the same output to true | Report a write conflict and commit neither region’s changes or effects |
| A arrives at a join before B | Record A’s arrival. Continue past the join once when B arrives |
| Two successful microsteps emit A, then B and A | The host receives A, B, A in that order at the macrostep boundary |
| An action updates context, sets an output and emits A. A later assignment in the same microstep exceeds its destination range | Neither write commits and A is discarded |
| The host receives Start then Stop. Start moves Idle → Initializing and queues Initialize | Initialize moves Initializing → Running before the first dispatch returns. The host then dispatches Stop, moving Running → Idle |
| Enter B with entry event E, B completes to C, C handles E | C receives E before the next external event |
| An incoming action increments a counter from 9 to 10. The branch tests whether the counter equals 10 | A decision takes the true branch. A junction selects the false branch before the increment |
| A dispatch starts in A, enters B and sets a motor output, then emits a notification. A later completion action overflows | Restore A, the original context and motor output. Deliver no notification. Retain the visit to B and the overflow in the diagnostic trace |
| A decision has no enabled branch and no fallback | Report a routing failure in the same macrostep without consuming another event |
| At tick 1000, start timers due at 1100 and 1500 | Request one wakeup at 1100. Canceling the first timer in a successful dispatch reschedules it for 1500 |
| A dispatch stages an earlier timer and then fails | Restore the previous timer configuration without calling either scheduler hook |
| Repeated timestamp followed by a backward timestamp | Accept the repeat. Reject the backward timestamp without mutation. |
| A periodic deadline exceeds the unsigned 64-bit maximum | Report overflow, restore the failed expiration and preserve accepted time and earlier commits. |
| Three timers due together, second fails, host retries at the same time | First commits once, second retains its deadline until successful retry, third remains pending until then. No duplicate effects. |
| Startup stages an output and then exceeds its automatic-work budget | Restore initialized values, publish no effects and allow an explicit startup retry |
| The host calls `stop()` with a child and parent active | Execute child exit actions before parent exit actions. A failure restores the pre-shutdown configuration |
| An output defaults to false and is true when the host calls `terminate()` | The output remains true until `reset()` restores false |
| A successful graceful exit action changes one of two outputs | Preserve the new value and leave the other output unchanged |
| A transition emits A and a graceful exit action emits B before root completion | Deliver A then B on success. If shutdown fails, deliver neither |
| A transition emits A and enters `terminal` in the same macrostep | Trace A as discarded. Preserve the resulting outputs |
| One region enters `terminal` while another region is active | End both regions without additional exit actions and cancel all timers |
| A and B complete to one another with budget 3, starting in A | A → B → A → B, then a limit diagnostic |

## Decisions before adopting the profile

- Specify numeric widths, overflow, division, floating point and enum behavior across Python and C. Define how existing opaque actions migrate to declarative effects.
- Decide how to handle a completed composite with no enabled completion transition and how to choose between matching fallbacks at different depths.
- Define the region ordering key and selection when one ancestor transition conflicts with several regional transitions of different priorities.
- Define input naming, missing or invalid samples, and migration of expressionless guards.
- Define queue bounds and environmental assumptions before making timing or liveness guarantees.
