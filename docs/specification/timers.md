# Timer declarations and scheduling

[Specification index](README.md) · Phase 1 draft

Declare and control timers, convert durations and follow the host clock contract.

## Declarations and scope

Declare timers in the optional top-level `timers` sequence. Each timer requires a unique `name`, a `duration` and an `event` naming a declared expiration event. The optional Boolean `periodic` defaults to `false` for a one-shot timer. State-local timer declarations are invalid.

An optional `scope` MUST resolve to a simple or composite state using the full state path ([State names and references](states.md#state-names-and-references)). Entering that state starts the timer automatically. Exiting it cancels the timer. A transition between descendants that leaves the scoped composite active does not restart its timer. Without `scope`, the timer starts inactive and actions control its lifetime.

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

Entering `Starting` starts only `startup_timeout`. Once an action starts `heartbeat`, leaving `Starting` has no effect on it. See [logical time](clock.md#logical-time).

## Duration literals

Timers use the shared [duration literal syntax](types.md#duration-literals) with the additional requirement that the interval MUST be strictly positive. Reject zero even when a unit is present.

Parse the decimal digits exactly and normalize equivalent durations to the same value without binary floating-point rounding. For example, `1.5s` equals `1500ms`, and `0.25ms` equals `250us`. Parsing MUST preserve the exact interval independently of host tick resolution. Convert to host ticks once the clock resolution is known.

## Host tick conversion

The host supplies the duration of one tick. Runtime or code generation configuration selects the conversion policy. Conversion MUST preserve the authored duration and leave the manifest unchanged.

For a host with a `1ms` tick, the [logical time rules](clock.md#logical-time) give the following results.

| Requested | Default (round up) | Strict |
|---|---|---|
| `250us` | 1 tick (`1ms`) | Reject |
| `1.1ms` | 2 ticks (`2ms`) | Reject |
| `1.5ms` | 2 ticks (`2ms`) | Reject |
| `10ms` | 10 ticks (`10ms`) | 10 ticks |

## Timer operations

An action can control a timer by naming it in a dedicated operation. Each operation MUST reference a declared timer. Duration overrides and runtime duration expressions are invalid. Starting or restarting a timer uses its declared duration converted under [Host tick conversion](timers.md#host-tick-conversion).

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

## Concurrent timer operations

Each explicit `start_timer`, `stop_timer` or `restart_timer` counts as a write to the named timer. If different concurrent regions request operations on the same timer in one microstep, the runtime MUST report a conflict. This includes identical requests and operations that would leave the timer unchanged.

Report the timer, the conflicting region paths and the operation requested by each region. [Roll back the entire macrostep](execution.md#commit-and-failure), including earlier microsteps. Publish no provisional scheduling changes.

Within one region, apply operations in action order. Requests in separate microsteps do not conflict. Automatic starts and cancellations on state entry and exit follow [scoped timer lifecycle ordering](#scoped-timer-lifecycle-ordering) and do not count as explicit regional writes.

## Explicit control of scoped timers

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

For the timer in [Declarations and scope](timers.md#declarations-and-scope), stopping `startup_timeout` leaves it inactive until explicitly started or restarted, or until `Starting` is reentered. Exiting `Starting` always cancels the timer. Reentry starts a fresh interval.

Validation MUST reject an operation when its execution outside the owning state is statically provable. Otherwise, executing it outside scope MUST fail the macrostep under [the rollback rules](execution.md#commit-and-failure).

## Scoped timer lifecycle ordering

On entry, start each state’s scoped timers before running its entry actions. On exit, run the state’s exit actions while its scope is still active, then cancel all its scoped timers. Apply this sequence separately to each state, entering ancestors before descendants and exiting descendants before ancestors.

An entry action can therefore stop an automatically started timer. A timer restarted by an exit action is still cancelled when that state exits. An explicit self-transition cancels the old interval and starts a fresh one on reentry. An internal transition leaves timers unchanged unless its actions operate on them.

All timer changes remain provisional until the macrostep commits.

## Fixed-rate periodic timers

A timer with `periodic: true` follows a fixed schedule. Starting or restarting it establishes the first deadline. Each subsequent scheduled deadline advances by one converted period from the preceding scheduled deadline. Processing delays do not shift the schedule.

For example, a 100ms timer started at 0ms has deadlines at 100ms, 200ms and 300ms. Processing the first expiration at 130ms leaves the second deadline at 200ms. An explicit restart at 130ms instead sets a fresh deadline at 230ms.

## Missed periodic expirations

When a time update reaches or passes multiple deadlines for one periodic timer, SMAL dispatches one expiration event for that timer. The next deadline is the first scheduled deadline strictly after the update, unless the timer is cancelled or restarted. The [execution trace](clock.md#logical-time) records the total expirations due and the number of additional expirations coalesced into that event.

For a 100ms timer started at 0ms, an update directly to 350ms covers the deadlines at 100ms, 200ms and 300ms. SMAL dispatches one event, records three elapsed expirations and two coalesced expirations, and schedules the next deadline at 400ms.

## Expiration ordering

Process due timers by earliest outstanding deadline, breaking ties by declaration order in `timers`. A coalesced expiration uses its earliest outstanding deadline. Transition priorities do not affect this order.

Each expiration runs as a separate macrostep. Before each dispatch, verify that the original expiration is still pending. Skip it if an earlier macrostep cancelled or restarted the timer.

For example, suppose `heartbeat` precedes `watchdog` in the declaration sequence and both are due at 500ms. SMAL dispatches `Heartbeat` first. If handling it restarts `watchdog`, SMAL skips the old `WatchdogTimeout` expiration and preserves the new deadline.

## External events and timer expirations

The host determines precedence by ordering its calls. External dispatch uses the current logical time. Only explicit time advancement processes due timers.

Suppose a timeout scoped to `Waiting` is due at 500ms and the host receives a response at that instant. Advancing time to 500ms first dispatches the timeout before the response. Dispatching the response first can exit `Waiting` and cancel the timeout before time advances. In the latter case, timers started by the response use the previous logical time.

## Input snapshots for time advancement

For a machine with inputs, the host MUST supply one complete snapshot per time advance, even when no timer is due. Validate it before advancing logical time ([Complete input snapshots](data.md#complete-input-snapshots)). All expiration macrosteps in that call share the same immutable snapshot. Each macrostep sees the context and outputs committed by preceding macrosteps.

For example, if two timers expire during one call, both handlers read the same `inputs.temperature`. If the first handler commits a change to `context.retry_count`, the second handler sees the updated count.

## Failed expiration recovery

If an expiration macrostep fails after time advances, logical time stays at the supplied timestamp. SMAL rolls back only the failed macrostep and returns control to the host. The failed expiration retains its original deadline. Later pending expirations remain pending. Earlier commits stand, and their effects are never replayed.

For example, suppose `Heartbeat` succeeds, `RetryConnection` fails and `UpdateDisplay` is still pending at 500ms. The host may explicitly advance time again to 500ms with a corrected snapshot. Processing resumes with `RetryConnection` under the usual ordering rules. SMAL never retries automatically.

## Logical clock and rollover

Logical timestamps and deadlines use unsigned 64-bit ticks. The host supplies the tick resolution independently ([Host tick conversion](timers.md#host-tick-conversion)). A platform adapter MAY extend a narrower hardware counter across rollovers before passing timestamps to SMAL. Hardware counter width and rollover handling belong outside the machine definition.

Equal timestamps are valid. Reject backward or out-of-range timestamps without changing the instance. Check deadline arithmetic for overflow, including periodic rescheduling. Report overflow and roll back the affected operation under [Logical time](clock.md#logical-time). For example, at tick `2^64 - 3`, a delay of two ticks is valid. A delay of three ticks overflows.
