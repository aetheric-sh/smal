# Host clock and expiration dispatch

[Specification index](README.md) · Phase 1 draft

Integrate a monotonic clock and handle delayed, simultaneous or failed expirations.

## Logical time

The host supplies nondecreasing unsigned 64-bit logical timestamps. Tick resolution is independent of clock width. Optional platform adapters handle hardware counter rollover before calling the runtime. Accept equal timestamps. Reject a backward timestamp or a value outside `0..2^64 - 1` before changing logical time or any instance state.

Check all deadline calculations, including the multiplication and addition used to skip missed periods. Deadlines MUST fit unsigned 64-bit ticks. On overflow, report a diagnostic and roll back the affected operation without wrapping or saturating. Overflow during a macrostep follows [Commit and failure](execution.md#commit-and-failure). During expiration processing, retain the accepted logical time and prior commits under the recovery rules below.

## Host operations

| Operation | Contract |
|---|---|
| `advance_time(now, inputs)` | Advance logical time and process due expirations. |
| `next_deadline()` | Report the earliest active absolute deadline in host ticks or indicate that no timer is active. |

Timed machines must support both operations. A polling host can use them directly. [Timer operations](timers.md#timer-operations) run in action order against the working configuration. Each fresh deadline equals the current logical time plus the converted duration. Changes stay provisional until the macrostep commits.

The host MUST serialize operations on each instance. Each call completes before the next begins. External dispatch MUST NOT advance logical time. Host call order determines precedence between external events and timer expirations. A successful `advance_time(now, inputs)` MUST finish processing all applicable expirations due through `now` before returning. Simulators and replay tools MUST preserve this call order, including the placement of time advances.

Validate one complete input snapshot per time advance under [Run-to-completion dispatch](execution.md#run-to-completion-dispatch), even when no expiration is due. Omit the input argument for machines without inputs. Every expiration macrostep in the call MUST use the same immutable snapshot, including for completion transitions and internal events. Each begins with the context and outputs committed by prior macrosteps. Replay MUST preserve the snapshot associated with each call.

## Clock initialization

The host MAY supply an unsigned 64-bit tick count at [startup](execution.md#instance-lifecycle). Omission selects tick zero. Reject an invalid count before entering any state. Set the working clock to the selected timestamp before evaluating startup guards or running actions. Every startup call to `now()` observes that value. Timers started during startup calculate deadlines from it.

With a 1ms tick, a five-second timer started at tick 12000 expires at tick 17000. Without an explicit timestamp it expires at tick 5000.

After successful startup, each time advance must equal or exceed the current timestamp. Failed startup restores the initialized instance at tick zero, discards provisional timers and permits an explicit retry with a new timestamp. Reset also clears logical time. A subsequent startup may select an earlier timestamp than the previous run.

## Reading logical time

The zero-argument built-in `now()` returns the machine’s current logical time as a `timestamp`. It never reads hardware or advances the clock. Every call within a macrostep observes the same timestamp, including calls during completion transitions and internal events.

All expirations dispatched by one `advance_time(now, inputs)` observe the supplied timestamp. For example, when the host advances to tick 350, handlers for deadlines at ticks 100 and 300 both read `350ticks`. External dispatch continues to observe that value until the next time advance.

## Ordering and coalescing

Order due timers by earliest outstanding deadline before coalescing. Break equal deadlines by position in the `timers` declaration sequence, earliest first. Transition priority MUST NOT affect expiration order. Dispatch each expiration as a separate run-to-completion macrostep. Immediately before dispatch, verify the pending expiration still belongs to the same active timer schedule. Skip stale expirations after cancellation or restart, including exit and reentry of the owning state.

For each active periodic timer with next deadline `d`, positive period `p` and current time `now` in ticks, no expiration is due if `now < d`. Otherwise compute `elapsed = 1 + floor((now - d) / p)` and advance directly to `d + elapsed * p` without iterating over missed periods. Dispatch one event for that timer and record `elapsed` and `coalesced = elapsed - 1` in the trace. Cancellation or restart during dispatch supersedes the calculated deadline.

## Failed expirations

If an expiration macrostep fails, stop the time advance immediately and return a diagnostic identifying the timer, triggering event and underlying error. Apply [Commit and failure](execution.md#commit-and-failure) only to the failed macrostep. Keep logical time at `now`, preserve earlier commits and leave unprocessed expirations pending. Consuming a one-shot expiration or advancing a periodic deadline is provisional until its macrostep commits. On failure restore the original due deadline, including for coalesced expirations.

The host MAY explicitly retry with the same timestamp and a new complete snapshot under [Run-to-completion dispatch](execution.md#run-to-completion-dispatch). Reevaluate pending timers in normal order without replaying committed expirations or their effects. No automatic retry is permitted.

## Duration conversion

Machines using duration literals require a positive host tick duration, even without timers. Divide each literal by the tick duration using exact arithmetic. The converted value must fit in [unsigned 64-bit ticks](types.md#duration-and-timestamp-arithmetic). Only timer intervals require a nonzero result. By default, round the quotient up to an integer so conversion never shortens the interval. Strict mode MUST reject a nonintegral quotient before startup. The runtime or code generator selects the policy. A generator MAY perform conversion at compile time when the target resolution is known.

Identify the affected literal and its timer when applicable. When rounding occurs, report the requested and effective durations. On strict rejection, report the requested duration, tick resolution and the duration rounding up would produce. Conversion MUST preserve the original declaration.

## Optional wakeup hooks

The host MAY provide `schedule_wakeup(deadline)` and `cancel_wakeup()`. Only one pending wakeup is needed per machine. After successful commit, replace a changed earliest deadline or cancel the wakeup when no timers remain. Recheck actual host time on wakeup. An early or stale wakeup alone cannot cause expiration. Rollback never rewinds the host clock. Untimed machines MUST incur no timer storage or scheduling work.
