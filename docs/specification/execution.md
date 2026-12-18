# Execution and lifecycle

[Specification index](README.md) · Phase 1 draft

Follow an instance from initialization through dispatch, commit, failure and shutdown.

## Execution model

Each machine instance owns its state independently. A machine MUST have exactly one root initial state.

| Term | Definition |
|---|---|
| Active configuration | Active leaf states and their enclosing composite states, including completed regions, completed composites and [pending join arrivals](states.md#waiting-regions) for suspended regions. |
| Microstep | One transition or a set of independent regional transitions applied together. |
| Macrostep | Startup, one external event, one timer expiration or graceful host shutdown, including all resulting automatic work. |
| Stable configuration | A configuration with no pending completion check or internal event. |
| Working configuration | The provisional state of the machine during a macrostep. |

A runtime MUST reject unsupported executable constructs with a diagnostic identifying the construct. Structural validity alone does not establish executability. Diagram visibility MUST NOT affect execution.

## Instance lifecycle

Operation names describe behavior. The host supplies the [required snapshots](data.md#complete-input-snapshots) even where a signature omits the input argument.

Lifecycle operations MUST return structured results. The host MAY configure dependencies and scheduling hooks between initialization and startup.

| Operation | Required behavior |
|---|---|
| `init()` | Set logical time to zero. Apply declared context and output defaults. Clear queues, effects and timers. Enter no state and execute no action. |
| `start(inputs, now=0)` | Validate inputs and the [initial timestamp](clock.md#clock-initialization) before entering the root initial state. Run to stability or termination. Failed startup restores the initialized instance and permits explicit retry. |
| `dispatch(event)` | Accept one declared external event on a stable, running instance. Apply [Run-to-completion dispatch](execution.md#run-to-completion-dispatch). |
| `advance_time(now, inputs)` | Advance logical time and process due expirations under [Logical time](clock.md#logical-time). |
| `stop(inputs)` | Perform graceful shutdown at a dispatch boundary under [Completion and shutdown](execution.md#completion-and-shutdown). |
| `terminate()` | Perform immediate termination at a dispatch boundary under [Completion and shutdown](execution.md#completion-and-shutdown). |
| `reset()` | Reset logical time to zero, restore declared defaults and clear queues, effects and timers. Return to initialized status. Restart requires `start()`. |

The runtime MUST reject dispatch before startup and repeated startup while running without changing the instance. Failure to leave the root initial state is a startup error.

## Run-to-completion dispatch

Dispatch MUST be synchronous and non-preemptive. The host buffers incoming external events while the instance is busy. Reentrant dispatch is an error.

External and internal events identify triggers only. Dispatch MUST reject an attached payload before execution. Event-related host data comes from the input snapshot. Queuing an internal event does not capture a separate copy of that data.

Before startup, external dispatch, time advancement or explicit graceful shutdown, the host MUST supply a complete snapshot of all declared inputs. No snapshot is required when none are declared. The runtime MUST reject missing, incorrectly typed or constraint-violating inputs before executing any macrostep or advancing logical time. Rejection leaves the instance unchanged and emits no effects. The runtime MUST NOT substitute defaults or values from a previous snapshot.

1. Hold the validated inputs immutable throughout the macrostep, including completion transitions and internal events. At startup, enter the root initial state and proceed to step 4.
2. For an event, select transitions under [Transition selection](transitions.md#transition-selection). Consume the event once. An undeclared event is an input error. If no transition handles a declared event, trace it as unhandled, leave the configuration unchanged and skip directly to step 5.
3. Execute the selected transitions under [Guards, actions and state hierarchy](execution.md#guards-actions-and-state-hierarchy) and [Regional execution](states.md#regional-execution). On target entry, append any `tgt_entry_evt` to the internal FIFO queue. Apply [Completion and shutdown](execution.md#completion-and-shutdown) if execution ends.
4. Check completion on startup and after every successful microstep, including internal transitions. If a completion transition is enabled, return to step 3 with the selected transition set.
5. If an internal event is pending, remove the oldest and return to step 2. Otherwise the machine is stable.

An entry event therefore reaches the configuration active after the completion chain. Transition priority MUST NOT reorder events.

A cycle of completion transitions, junctions or internal events can prevent a synchronous dispatch from returning.

## Guards, actions and state hierarchy

[Guards](transitions.md#guard-access) MUST be side-effect-free Boolean expressions. Each selection uses one snapshot of context, outputs and the active configuration across all regions, together with the immutable macrostep inputs. A guard cannot observe a write or state change made by another transition selected in the same microstep. A subsequent completion check sees the updated working configuration. Junction paths use the snapshot taken before the incoming actions. Negate individual references as specified and combine them by short-circuiting logical AND ([Evaluation order and short-circuiting](expressions.md#evaluation-order-and-short-circuiting)). An empty guard list is true. Evaluation errors fail the macrostep, even if a fallback exists.

Actions and their operations MUST execute in list order. A `call` executes the called action to completion before the caller continues. Both share the same region’s working values and macrostep. A call never commits changes independently. Failure in a called action aborts the entire macrostep under [Commit and failure](execution.md#commit-and-failure). Validation MUST reject direct and indirect action call cycles.

Evaluate assignments in declaration order, check destination types and make earlier writes visible to later expressions in the same region. Inputs and constants are read-only. Context stores internal values. Outputs persist until changed. Each emission creates a distinct, ordered host request. At emission, evaluate the arguments against the current working values visible to the action, check parameter types and constraints, and capture the results by value. Later writes MUST NOT alter earlier requests. Delivery occurs only at successful macrostep completion subject to [Completion and shutdown](execution.md#completion-and-shutdown). Argument evaluation or conversion failure triggers rollback under [Commit and failure](execution.md#commit-and-failure). Effects return no value to the machine. The host reports results through subsequent events and input snapshots.

Execute the exit actions of all states being left, then the transition actions, then the entry actions of all states being entered. Within each state, execute named actions in list order. An entry or exit action failure rolls back the entire macrostep under [Commit and failure](execution.md#commit-and-failure).

An internal transition executes actions without exit or re-entry. An explicit self-transition exits and re-enters its source. Exit descendants before ancestors and enter ancestors before descendants. Sibling transitions retain their shared parent. Targeting a composite follows its initial path. Targeting a descendant directly bypasses intervening default branches.

## Completed composites

If no completion transition is enabled when a composite completes, keep the composite active and record its completion in the working configuration. This is a valid waiting configuration. Completion does not propagate implicitly to the parent. A nested `final` records completion without becoming a waiting pseudostate.

Completed regions perform no further behavioral work until exit or reentry. Other active regions continue. Event transitions on the completed composite and its ancestors remain eligible. For example, `is_active(states.Operating)` remains true while the completed `Operating` composite waits.

Resume [normal dispatch](#run-to-completion-dispatch). Recheck completion after each subsequent successful microstep while the composite remains completed. An unhandled event alone never causes a recheck. Exit clears the completion record. Reentry follows the normal entry rules.

## Completion and shutdown

| Trigger | Behavior | Pending effects |
|---|---|---|
| Nested `final` | Complete the enclosing sequential composite or region. Check composite completion before queued events. Other regions continue. | Retain for the macrostep. |
| Root `final` or successful `stop(inputs)` | Finish gracefully after applicable exit actions. | Deliver in order, including exit effects. |
| `terminal` at any depth or `terminate()` | End the entire machine without additional exit actions. | Discard across all regions. |

When inputs are declared, `stop(inputs)` requires a fresh, complete snapshot even if no exit action reads it. Validate it before running any exit action. Missing or invalid inputs leave the instance unchanged. All exit actions share that immutable snapshot. Omit the argument for machines without inputs. Graceful shutdown never advances logical time.

Reaching root `final` uses the current macrostep’s snapshot, including during an expiration. Immediate `terminate()` requires no snapshot because it runs no additional actions.

Successful machine-wide shutdown MUST cancel timers and scheduled wakeups, trace and discard pending events, preserve context and perform no automatic output writes. Graceful exit assignments remain in effect. The host controls physical outputs. Further events require reset and startup.

## Commit and failure

Each successful microstep updates only the working configuration. Later microsteps see those changes. Only successful macrostep completion publishes the configuration, outputs and eligible effects to the host. Begin the next macrostep with no pending effects.

On execution failure, the runtime MUST stop dispatch, restore the pre-macrostep configuration across all regions, and restore context, outputs, join progress, internal events and logical timers. Discard pending effects and scheduling changes. Return the diagnostic and trace with provisional changes marked as rolled back. The host owns recovery. No automatic retry occurs.

## Results and traces

Return the resulting configuration, context and execution status. Trace the input snapshot once per macrostep. For each microstep record the trigger, source, selection, actions, data changes, effects, target, queued events and regional commit boundaries. Distinguish delivered, discarded and rolled-back effects. Record unhandled events and failures with their locations. A dispatch reports stable, finished or failed status.
