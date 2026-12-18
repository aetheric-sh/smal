# SMAL Language Specification — Execution Semantics

**Phase 1 draft** · Observable behavior of a single SMAL machine instance

This document defines the execution rules shared by interpreters, verification backends and generated firmware. It covers the agreed execution model. The [working draft](SMAL_language_specification.md) retains implementation notes and example traces.

Sections 1–11 use **MUST** for requirements, **MUST NOT** for prohibitions and **MAY** for optional behavior. Section 12 lists unresolved decisions. Imperative instructions in these sections are requirements. Operation names describe semantics independently of any programming language or calling convention.

## 1. Execution model

Each machine instance owns its state independently. A machine MUST have exactly one root initial state.

| Term | Definition |
|---|---|
| Active configuration | Active leaf states and their enclosing composite states, including progress at joins. |
| Microstep | One transition or a set of independent regional transitions applied together. |
| Macrostep | Startup, one external event, one timer expiration or graceful host shutdown, including all resulting automatic work. |
| Stable configuration | A configuration with no pending completion check or internal event. |
| Working configuration | The provisional state of the machine during a macrostep. |

A runtime MUST reject unsupported executable constructs with a diagnostic identifying the construct. Structural validity alone does not establish executability. Diagram visibility MUST NOT affect execution.

## 2. Instance lifecycle

Lifecycle operations MUST return structured results. The host MAY configure dependencies and scheduling hooks between initialization and startup.

| Operation | Required behavior |
|---|---|
| `init()` | Apply declared context and output defaults. Clear queues, effects and timers. Enter no state and execute no action. |
| `start()` | Capture inputs and enter the root initial state. Run to stability or termination. Failed startup restores the initialized instance and permits explicit retry. |
| `dispatch(event)` | Accept one declared external event on a stable, running instance. Apply §3. |
| `advance_time(now, inputs)` | Advance logical time and process due expirations under §8.2. |
| `stop()` | Perform graceful shutdown at a dispatch boundary under §7. |
| `terminate()` | Perform immediate termination at a dispatch boundary under §7. |
| `reset()` | Restore declared defaults and clear queues, effects and timers. Return to initialized status. Restart requires `start()`. |

The runtime MUST reject dispatch before startup and repeated startup while running without changing the instance. Failure to leave the root initial state is a startup error.

## 3. Run-to-completion dispatch

Dispatch MUST be synchronous and non-preemptive. The host buffers incoming external events while the instance is busy. Reentrant dispatch is an error.

External and internal events identify triggers only. Dispatch MUST reject an attached payload before execution. Event-related host data comes from the input snapshot. Queuing an internal event does not capture a separate copy of that data.

Before startup, external dispatch or time advancement, the host MUST supply a complete snapshot of all declared inputs. No snapshot is required when none are declared. The runtime MUST reject missing, incorrectly typed or constraint-violating inputs before executing any macrostep or advancing logical time. Rejection leaves the instance unchanged and emits no effects. The runtime MUST NOT substitute defaults or values from a previous snapshot.

1. Hold the validated inputs immutable throughout the macrostep, including completion transitions and internal events. At startup, enter the root initial state and proceed to step 4.
2. For an event, select transitions under §4. Consume the event once. An undeclared event is an input error. If no transition handles a declared event, trace it as unhandled, leave the configuration unchanged and skip directly to step 5.
3. Execute the selected transitions under sections 5 and 6. On target entry, append any `tgt_entry_evt` to the internal FIFO queue. Apply §7 if execution ends.
4. Check completion on startup and after every successful microstep, including internal transitions. If a completion transition is enabled, return to step 3 with the selected transition set.
5. If an internal event is pending, remove the oldest and return to step 2. Otherwise the machine is stable.

An entry event therefore reaches the configuration active after the completion chain. Transition priority MUST NOT reorder events.

Automatic work MUST respect the configured execution budget. Count completion transitions and internal dispatches, including unhandled internal events. Bound junction path selection as well. If additional work exceeds the budget, fail under §8. Conformance fixtures MUST specify a positive budget.

## 4. Transition selection

An omitted event denotes completion and requires a target. An omitted target denotes an internal transition and requires an event. An internal transition MUST NOT declare a target entry event.

For an event, collect matching transitions along every active path, from leaf to root. Include each shared ancestor transition once. Preserve the declared composite source. Completion is a separate trigger with the same selection rules.

For each set of competing candidates, the runtime MUST apply the following procedure.

1. Evaluate ordinary guards against the same pre-selection context and input snapshot.
2. If any ordinary candidate is enabled, retain those with the highest numeric `priority` (default `0`). Among those, retain the candidates with the deepest source.
3. Select the unique remaining candidate. A tie is an ambiguity error before any action executes. Report the tied transitions and priority.
4. If no ordinary candidate is enabled, select the sole applicable transition marked `fallback: true`, if present. Without a fallback, no transition fires.

Declaration order MUST NOT break ties. Fallbacks cannot resolve ambiguity or override enabled ordinary ancestors. Reject explicit `guards` or `priority` on a fallback. Reject multiple fallbacks for the same source and trigger before execution. Independent regions may select transitions together under §6.

## 5. Guards, actions and state hierarchy

Guards MUST be side-effect-free Boolean expressions over typed inputs, context, constants and enum members. Negate individual references as specified and combine them by short-circuiting logical AND (§10.3). An empty guard list is true. Evaluation errors fail the macrostep, even if a fallback exists.

Actions and their operations MUST execute in list order. A `call` executes the called action to completion before the caller continues. Both share the same region’s working values and macrostep. A call never commits changes independently. Failure in a called action aborts the entire macrostep under §8.1. Validation MUST reject direct and indirect action call cycles.

Evaluate assignments in declaration order, check destination types and make earlier writes visible to later expressions in the same region. Inputs and constants are read-only. Context stores internal values. Outputs persist until changed. Each emission creates a distinct, ordered host request. At emission, evaluate the arguments against the current working values visible to the action, check parameter types and constraints, and capture the results by value. Later writes MUST NOT alter earlier requests. Delivery occurs only at successful macrostep completion subject to §7. Argument evaluation or conversion failure triggers rollback under §8.1. Effects return no value to the machine. The host reports results through subsequent events and input snapshots.

Execute the exit actions of all states being left, then the transition actions, then the entry actions of all states being entered. Within each state, execute named actions in list order. An entry or exit action failure rolls back the entire macrostep under §8.1.

An internal transition executes actions without exit or re-entry. An explicit self-transition exits and re-enters its source. Exit descendants before ancestors and enter ancestors before descendants. Sibling transitions retain their shared parent. Targeting a composite follows its initial path. Targeting a descendant directly bypasses intervening default branches.

### 5.1 Pseudostates

Routing MUST resolve within the macrostep. A missing required successor is an execution error. A pseudostate MUST NOT wait for external input.

| Kind | Required semantics |
|---|---|
| `initial` | Exactly one unconditional outgoing completion transition. |
| `decision` | Evaluate branches after incoming assignments take effect. |
| `junction` | Select the entire consecutive junction path using the context before incoming actions. Then execute actions in path order. |
| `entry`, `exit` | Route through a named composite boundary. |
| `fork`, `join` | Activate or synchronize regions under §6. |
| `final`, `terminal` | Apply §7. |
| `error` | Reserved for future recovery behavior. Execution errors follow §8. |

## 6. Concurrent regions

Concurrency is logical. Broadcast each event to all active regions. An event is unhandled only if no region or enclosing state handles it. A transition exiting a composite conflicts with transitions inside it.

Entering a concurrent composite activates all its regions. Regions share the machine’s inputs and context. Execute independent selections sequentially in the declaration order of the enclosing composite’s `regions` sequence. Apply this rule recursively within nested composites. Each region reads the shared starting values and its own staged writes. Writing the same context variable or output in multiple regions is an error, even for identical values. Identify the regions and destination in the diagnostic.

Commit all regions together to the working configuration before checking completion. Preserve effect order within and across regions.

A fork activates all regions of one concurrent composite in one macrostep, using one outgoing target per region. A join records arrivals in the enclosing configuration and proceeds when every region identified by its incoming sources has arrived. A join may synchronize a subset of regions. A composite completes when all required regions reach final states. Exiting it deactivates all regions. Communication between independent machine instances is outside this contract.

## 7. Completion and shutdown

| Trigger | Behavior | Pending effects |
|---|---|---|
| Nested `final` | Complete the enclosing region. Check composite completion before queued events. Other regions continue. | Retain for the macrostep. |
| Root `final` or successful `stop()` | Finish gracefully after applicable exit actions. | Deliver in order, including exit effects. |
| `terminal` at any depth or `terminate()` | End the entire machine without additional exit actions. | Discard across all regions. |

Successful machine-wide shutdown MUST cancel timers and scheduled wakeups, trace and discard pending events, preserve context and perform no automatic output writes. Graceful exit assignments remain in effect. The host controls physical outputs. Further events require reset and startup.

## 8. Atomicity, time and observable results

### 8.1 Commit and failure

Each successful microstep updates only the working configuration. Later microsteps see those changes. Only successful macrostep completion publishes the configuration, outputs and eligible effects to the host. Begin the next macrostep with no pending effects.

On execution failure, the runtime MUST stop dispatch, restore the pre-macrostep configuration across all regions, and restore context, outputs, join progress, internal events and logical timers. Discard pending effects and scheduling changes. Return the diagnostic and trace with provisional changes marked as rolled back. The host owns recovery. No automatic retry occurs.

### 8.2 Logical time

The host supplies nondecreasing unsigned 64-bit logical timestamps. Tick resolution is independent of clock width. Optional platform adapters handle hardware counter rollover before calling the runtime. Accept equal timestamps. Reject a backward timestamp or a value outside `0..2^64 - 1` before changing logical time or any instance state.

Check all deadline calculations, including the multiplication and addition used to skip missed periods. Deadlines MUST fit unsigned 64-bit ticks. On overflow, report a diagnostic and roll back the affected operation without wrapping or saturating. Overflow during a macrostep follows §8.1. During expiration processing, retain the accepted logical time and prior commits under the recovery rules below.

SMAL manages declared durations, activation, cancellation, periodic behavior and expiration events. Timed machines MUST support advancing time and querying the earliest absolute deadline. Expiration follows normal dispatch and cannot preempt a macrostep. Enter states from outermost to innermost, starting each state’s scoped timers before its entry actions. Exit states from innermost to outermost, keeping each scope active through its exit actions and cancelling its timers immediately afterward. Unscoped timers start inactive and are controlled by actions.

Before applying any explicit timer operation, check that its owning state, if any, is active in the working configuration. An active descendant keeps its enclosing state active. Reject statically provable scope violations during validation. A runtime scope violation fails the macrostep under §8.1. Reentering the owning state starts a fresh interval even if an action previously stopped the timer.

Timer operations execute in action order against the working timer configuration. `start_timer` starts an inactive timer and preserves an active timer’s deadline. `stop_timer` cancels an active timer and leaves an inactive timer unchanged. `restart_timer` always sets a fresh deadline. Each new deadline is the current logical time plus the converted duration. Timer changes follow the macrostep commit and rollback rules.

Periodic timers use fixed-rate scheduling. Each successive scheduled deadline equals the previous scheduled deadline plus the period converted to host ticks. Late processing preserves the schedule. An explicit restart establishes a new schedule from the current logical time.

The host MUST serialize operations on each instance. Each call completes before the next begins. External dispatch MUST NOT advance logical time. Host call order determines precedence between external events and timer expirations. A successful `advance_time(now, inputs)` MUST finish processing all applicable expirations due through `now` before returning. Simulators and replay tools MUST preserve this call order, including the placement of time advances.

Validate one complete input snapshot per time advance under §3, even when no expiration is due. Omit the input argument for machines without inputs. Every expiration macrostep in the call MUST use the same immutable snapshot, including for completion transitions and internal events. Each begins with the context and outputs committed by prior macrosteps. Replay MUST preserve the snapshot associated with each call.

Order due timers by earliest outstanding deadline before coalescing. Break equal deadlines by position in the `timers` declaration sequence, earliest first. Transition priority MUST NOT affect expiration order. Dispatch each expiration as a separate run-to-completion macrostep. Immediately before dispatch, verify the pending expiration still belongs to the same active timer schedule. Skip stale expirations after cancellation or restart, including exit and reentry of the owning state.

For each active periodic timer with next deadline `d`, positive period `p` and current time `now` in ticks, no expiration is due if `now < d`. Otherwise compute `elapsed = 1 + floor((now - d) / p)` and advance directly to `d + elapsed * p` without iterating over missed periods. Dispatch one event for that timer and record `elapsed` and `coalesced = elapsed - 1` in the trace. Cancellation or restart during dispatch supersedes the calculated deadline.

If an expiration macrostep fails, stop the time advance immediately and return a diagnostic identifying the timer, triggering event and underlying error. Apply §8.1 only to the failed macrostep. Keep logical time at `now`, preserve earlier commits and leave unprocessed expirations pending. Consuming a one-shot expiration or advancing a periodic deadline is provisional until its macrostep commits. On failure restore the original due deadline, including for coalesced expirations.

The host MAY explicitly retry with the same timestamp and a new complete snapshot under §3. Reevaluate pending timers in normal order without replaying committed expirations or their effects. No automatic retry is permitted.

For timed machines, the host MUST declare a positive tick duration. Divide each requested duration by the tick duration using exact arithmetic. By default, round the quotient up to an integer so conversion never shortens the interval. Strict mode MUST reject a nonintegral quotient before startup. The runtime or code generator selects the policy. A generator MAY perform conversion at compile time when the target resolution is known.

When rounding occurs, report the timer, requested duration and effective duration. On strict rejection, report the timer, requested duration, tick resolution and the duration rounding up would produce. Conversion MUST preserve the original declaration.

The host MAY provide wakeup scheduling and cancellation hooks. After successful commit, replace a changed earliest deadline or cancel the wakeup when no timers remain. Recheck actual host time on wakeup. An early or stale wakeup alone cannot cause expiration. Rollback never rewinds the host clock. Untimed machines MUST incur no timer storage or scheduling work.

### 8.3 Results and traces

Return the resulting configuration, context and execution status. Trace the input snapshot once per macrostep. For each microstep record the trigger, source, selection, actions, data changes, effects, target, queued events and regional commit boundaries. Distinguish delivered, discarded and rolled-back effects. Record unhandled events and failures with their locations. A dispatch reports stable, finished or failed status.

## 9. Type system

### 9.1 Type categories

| Category | Types | Meaning |
|---|---|---|
| Fundamental | `bool` | The two logical values true and false, distinct from integers. |
| Fundamental | `int8`, `int16`, `int32`, `int64` | Signed two’s complement integers of the indicated width. |
| Fundamental | `uint8`, `uint16`, `uint32`, `uint64` | Unsigned integers of the indicated width. |
| Fundamental | `float32`, `float64` | IEEE 754 binary32 and binary64, respectively. |
| Derived | `byte`, `char8` | A raw octet and a single 8-bit character, respectively. |
| Derived | `duration`, `timestamp` | An elapsed interval and an instant on the logical clock, respectively. |
| Composite | `array<T, N>`, `vector<T, N>`, `string<N>`, `struct` | Fixed-length arrays, bounded vectors, null-terminated ASCII strings and records with named fields. |
| User-defined | Enumerations, aliases and constrained types | Named value sets, alternate type names and restrictions on admissible values. |

For width *w*, signed integers range from `-2^(w-1)` through `2^(w-1) - 1`. Unsigned integers range from 0 through `2^w - 1`. Both ranges include their endpoints.

### 9.2 Representation and portability

Validation and expression evaluation MUST preserve derived type identity even when two types share a storage representation. For example, a timestamp and a duration represent different quantities even if both store integer ticks.

All storage requirements MUST be statically bounded. Machine definitions MUST NOT expose pointers, references or platform-dependent types such as native C `int`, `long` or `size_t`. A backend MUST reject any type it cannot represent faithfully.

### 9.3 Conversions

An implicit conversion between fundamental numeric types is permitted only when the destination can represent every value of the source type exactly. This test uses the source type’s full range, regardless of the current value. A numeric literal MAY take its destination type directly when its value is exactly representable.

Boolean values MUST NOT implicitly convert to or from numbers. Derived types and enumerations MUST NOT implicitly convert to or from their underlying representations. Sharing a representation does not permit implicit conversion between distinct semantic types.

Other supported numeric conversions MUST be explicit and checked. Validation MUST reject implicit conversions that violate these rules and explicit conversions known to be invalid. When validity depends on runtime data, the runtime MUST check the value before writing the destination. Failure triggers macrostep rollback under §8.1.

| Source | Destination | Assignment |
|---|---|---|
| `uint8` | `int16` | Implicit. All values fit. |
| `int8` | `uint16` | Explicit. Negative values fail. |
| `uint16` | `float32` | Implicit. All values are exact. |
| `uint32` | `float32` | Explicit. Some values lose precision. |
| Literal `42` | `uint8` | Accepted directly. |
| Literal `300` | `uint8` | Rejected during validation. |

### 9.4 Integer arithmetic and promotion

For integer addition, subtraction and multiplication, the result type MUST be inferred independently of the assignment destination. Apply these rules to each operation in an expression. Integer literals contribute their exact values.

For each typed integer operand, range analysis MUST use the least and greatest values permitted by its representation and all mandatory declared and inherited constraints (§9.14). An unconstrained operand contributes its full type range. A current runtime value alone cannot narrow these bounds.

These bounds determine arithmetic promotion only. They do not authorize operations on otherwise incompatible types, change implicit conversion rules (§9.3) or waive destination constraints.

Compute the mathematical lower and upper bounds without truncation. Select the narrowest fundamental integer type that contains both bounds. If signed and unsigned types of that width both suffice, prefer unsigned. If no single fundamental integer type can represent the entire inferred range, validation MUST reject the operation. This limit applies independently to every intermediate result, even on backends with wider arithmetic. An enclosing conversion, wrapping operation or saturation operation cannot make an invalid intermediate valid.

| Operation | Inclusive result range | Inferred type |
|---|---|---|
| `uint8 + uint8` | 0 to 510 | `uint16` |
| `uint8 - uint8` | −255 to 255 | `int16` |
| `uint8 * uint8` | 0 to 65025 | `uint16` |
| `int8 + int8` | −256 to 254 | `int16` |
| `uint8 + 1` | 1 to 256 | `uint16` |
| `uint32 * uint32` | 0 to `(2^32 - 1)^2` | `uint64` |
| `uint8 + uint8` (each constrained to 0 through 100) | 0 to 200 | `uint8` |
| `uint64 + 1` (operand constrained to 0 through `2^64 - 2`) | 1 to `2^64 - 1` | `uint64` |
| `uint64 + 1` (unconstrained) | 1 to `2^64` | Rejected |
| `uint64 - 1` | −1 to `2^64 - 2` | Rejected |

Assignment follows §9.3. For a `uint8` counter, `counter + 1` produces a `uint16`. Storing the result back into the counter requires an explicit checked conversion, even when the current value is small.

### 9.5 Integer overflow and underflow

Integer arithmetic and conversions are checked by default. A checked result outside its required type’s range MUST fail validation if the violation is statically provable. Otherwise, an out-of-range result at runtime MUST fail the macrostep and trigger rollback under §8.1.

An expression MAY explicitly request wrapping or saturation for a particular integer result. The choice applies only to that operation. Workspace settings MUST NOT change these semantics.

| Operation | Result for mathematical integer `x` and target type `T` of width `w` |
|---|---|
| Checked | Return `x` if representable in `T`. Otherwise report an error. |
| Wrap | Compute the least nonnegative remainder `r = x mod 2^w`. For signed `T` with `r >= 2^(w-1)`, return `r - 2^w`. Otherwise return `r`. |
| Saturate | Return `min(max(x, min(T)), max(T))`. |

All backends MUST produce the same results. Generated C MUST avoid undefined signed overflow, including in intermediate calculations.

| Target | Input | Checked | Wrap | Saturate |
|---|---:|---:|---:|---:|
| `uint8` | 256 | Error | 0 | 255 |
| `uint8` | -1 | Error | 255 | 0 |
| `int8` | 128 | Error | -128 | 127 |
| `int8` | -129 | Error | 127 | -128 |

### 9.6 Division and remainder

For integer operands `a` and `b` with a nonzero divisor, the following operations produce integer results. Let *q* denote the exact mathematical quotient.

| Operation | Result |
|---|---|
| `a / b` | Truncate *q* toward zero. |
| `a % b` | Return `a - (a / b) * b`. A nonzero remainder has the sign of `a`. |
| `floor_div(a, b)` | Greatest integer less than or equal to *q*. |
| `ceil_div(a, b)` | Least integer greater than or equal to *q*. |
| `mod(a, b)` | Unique integer `r` satisfying `0 <= r < abs(b)` such that `a - r` is divisible by `b`. |

| `a` | `b` | `a / b` | `a % b` | `floor_div(a, b)` | `ceil_div(a, b)` | `mod(a, b)` |
|---:|---:|---:|---:|---:|---:|---:|
| 7 | 3 | 2 | 1 | 2 | 3 | 1 |
| -7 | 3 | -2 | -1 | -3 | -2 | 2 |
| 7 | -3 | -2 | 1 | -3 | -2 | 1 |
| -7 | -3 | 2 | -1 | 2 | 3 | 2 |

Apply §9.4 to the mathematical result range of each integer operation over nonzero divisors. For example, dividing an unconstrained `int64` by `-1` MUST fail validation. The possible results include both negative values and `2^63`, which no single supported integer type can represent together.

The `/` operator performs floating-point division only when at least one operand is floating-point and the operands are compatible under §9.3. The assignment destination does not change the operation.

For every operation in this section, a statically provable zero divisor MUST fail validation. A zero divisor encountered during execution MUST fail the macrostep and trigger rollback under §8.1.

### 9.7 Floating-point semantics

SMAL permits only finite IEEE 754 binary32 (`float32`) and binary64 (`float64`) values. NaNs and positive or negative infinity are invalid in literals, inputs, stored values and intermediate results.

Each arithmetic operation MUST round its result to the expression’s format using round to nearest, ties to even, before the next operation uses it. Backends MUST preserve subnormal values and signed zero. They MUST NOT silently flush subnormals to zero, retain excess intermediate precision or fuse separate operations. A backend unable to honor these rules MUST reject compilation.

Equality compares numerical values exactly, without a tolerance. Positive and negative zero compare equal even though their signs are preserved. Division by either zero follows §9.6. Overflow and nonfinite values MUST fail validation when statically provable and otherwise trigger macrostep rollback under §8.1. The wrapping and saturation rules in §9.5 apply only to integers.

These arithmetic rules do not relax the exactness requirements for implicit conversions and literals in §9.3.

### 9.8 Enumerations

Each enumeration defines a distinct type. Its fixed-width integer `storage_type` defaults to `uint8`. Member names and numeric values MUST be unique within the enumeration, and each value MUST fit the storage type. A qualified reference such as `MotorMode.Idle` identifies a member directly. An unqualified reference is valid only when its enumeration is unambiguous.

Assignment and equality comparisons require the same enumeration type. Ordering and arithmetic are prohibited. Integer conversions MUST be explicit and checked under §9.3. Conversion from an integer also requires a valid value of the destination enumeration.

**Ordinary enumerations.** Only member values are valid. The first omitted value defaults to zero if it is the first member. Each subsequent omitted value increments the preceding value by one. With `include_null`, reserve zero for the generated `null` member and skip zero during automatic assignment. Bitwise operations are prohibited.

**Flag enumerations.** With `flags: true`, each nonzero member represents one bit. Automatically assigned flags use successive powers of two starting at one. Zero denotes the empty set. Bitwise union (`|`), intersection (`&`) and symmetric difference (`^`) require operands of the same flag type and preserve that type. A combination is valid exactly when it fits the storage type and contains no undeclared bits.

For example, if `Permissions` declares only `Read = 1` and `Write = 2`, the integer 3 converts to their union. Conversion of 4 fails because that bit is undeclared.

The options `include_null` and `include_count` reserve the corresponding generated names. A generated count MUST NOT introduce an additional flag bit.

### 9.9 Arrays and bounded vectors

Both collection types store elements of type `T` with a compile-time capacity `N`. Storage MUST be statically bounded. Neither type requires dynamic allocation.

| Type | `len(x)` | `capacity(x)` | Length changes |
|---|---|---|---|
| `array<T, N>` | Always `N` | `N` | Prohibited |
| `vector<T, N>` | Current element count, from 0 through `N` | `N` | Append, remove and clear within capacity |

Indices MUST be integers satisfying `0 <= i < len(x)` for both reads and writes. For example, a vector of length 3 and capacity 8 permits indices 0, 1 and 2. Writing index 3 does not append an element. Negative indices are invalid.

Validation MUST reject statically provable bounds violations. A runtime bounds violation, including an append to a full vector, MUST trigger macrostep rollback under §8.1.

Collections have value semantics. Mutating a copy leaves the original unchanged. Element assignments follow §9.3. Implicit conversion between arrays and vectors is prohibited. Nested arrays represent multiple dimensions, with each index checked independently. In an array initializer, `fill(value)` initializes all `N` elements to the supplied value.

### 9.10 Strings

A `string<N>` holds at most `N` ASCII characters followed by a mandatory zero byte (NUL). The capacity `N` MUST be a compile-time constant. Storage reserves `N + 1` bytes. Neither the length nor the capacity includes the terminator.

Each content byte MUST lie in the range `0x01` through `0x7F`. The first NUL marks the end of the string. The empty string begins with NUL. An embedded NUL in a literal or other explicitly sized text value is invalid.

Validation MUST reject statically known encoding and capacity violations. A violation during execution MUST trigger rollback under §8.1. Implementations MUST NOT silently truncate text.

For example, `string<4>` can hold `"SMAL"` as `53 4D 41 4C 00` in hexadecimal. Both `"SMAL!"` and `"café"` are invalid for this type.

### 9.11 Structures

A structure is a named type with uniquely named fields. Distinct structure declarations define distinct types, even when their fields are identical. Fields MAY contain any statically bounded type, including nested structures and collections. Validation MUST reject direct and indirect recursion, including cycles through collection elements. Structures cannot declare methods or inherit from other types.

Each field MUST have a value before execution begins. A field declaration MAY supply a default for use when an initializer omits that field. Field access uses dot notation, as in `drive.motors[0].speed`. Field assignments follow §9.3.

Whole-structure assignment requires the same structure type and copies every field by value. Subsequent changes to a nested field in the copy MUST leave the original unchanged. Two values of the same structure type are equal exactly when all corresponding fields compare equal. Ordering comparisons are prohibited.

Backends MAY choose alignment, padding and field layout unless an explicit interoperability or serialization contract specifies them. Padding bytes MUST NOT affect equality.

### 9.12 Literals and constants

A constant is an immutable compile-time binding. Each declaration MUST specify a name and exactly one of `value` (a literal) or `expr` (a constant expression). A string in `value` is literal text. The optional `type` declares the destination type. The optional `description`, `unit` and `radix` fields are metadata and MUST NOT affect evaluation or type identity.

Constant expressions MAY reference other constants. Validation MUST reject dependency cycles, references to runtime inputs, context or outputs, and expressions that cannot be evaluated at compile time. Integer constants MAY specify collection capacities and other compile-time dimensions.

A typed constant MUST satisfy its declared type under §9.3. An untyped numeric constant retains its exact mathematical value until a type is required. For range analysis, an untyped integer constant contributes the singleton range of its value, just as an integer literal does. Compile-time evaluation MUST respect the operator rules and intermediate range limits in §§9.4–9.7.

For example, with an untyped constant `INCREMENT` equal to 1 and a `uint8` variable `counter`, the expression `counter + INCREMENT` has range 1 through 256 and type `uint16`.

### 9.13 Type aliases and distinct named types

A named type declaration specifies a name, a `kind` and an underlying `type`. Validation MUST reject direct and indirect cycles in type definitions.

| Kind | Identity and conversion |
|---|---|
| `alias` | The name denotes the underlying type and inherits its operations and conversion rules. No conversion is required between the two names. |
| `distinct` | The declaration creates a new type identity. Conversion to or from its underlying type MUST be explicit. |

An alias of a distinct type retains that type’s identity. Two distinct declarations remain incompatible for implicit assignment even when their representations match. Explicit conversions MUST enforce destination range and value constraints under §9.3.

Both forms use the storage representation of the underlying type. Type identity requires no runtime tag.

For example, an alias `Counter` of `uint32` is interchangeable with `uint32`. Distinct types `Temperature` and `Voltage` based on `int16` cannot be assigned to one another implicitly.

### 9.14 Declarative value constraints

A `constraints` mapping restricts the values permitted by the underlying type. All declared and inherited constraints apply together. Constraint parameters MAY reference compile-time constants (§9.12). Aliases inherit the constraints of their underlying type.

| Constraint | Requirement |
|---|---|
| `min`, `max` | The numeric value is at least the minimum and at most the maximum, respectively. |
| `exclusive_min`, `exclusive_max` | The numeric value is strictly above the minimum and strictly below the maximum, respectively. |
| `allowed` | The value belongs to the specified set. |
| `excluded` | The value does not belong to the specified set. |
| `multiple_of` | The integer value is divisible by the specified positive integer. |
| `min_length`, `max_length` | The collection’s current length lies within the specified inclusive bounds. |

Validation MUST reject constraints incompatible with the underlying type and combinations that admit no value. Constraints cannot extend a type’s representable range or a collection’s capacity. Workspace policies MUST NOT disable constraint enforcement.

Every initialization, assignment and explicit conversion MUST satisfy the destination constraints. Validation MUST reject statically provable violations. A violation during execution MUST trigger macrostep rollback under §8.1.

For example, a `uint16` with `min: 16`, `max: 4096` and `multiple_of: 16` accepts 16 and 4096. It rejects 24 even though 24 lies within the inclusive bounds.

## 10. Expressions

### 10.1 Language and evaluation

SMAL defines a single expression language for guards, assignment values and constant expressions. Its syntax uses familiar Python conventions, including `and`, `or`, `not` and parentheses. SMAL defines the meaning of each construct independently of the host language. For example, `7 / 3` evaluates to the integer `2` under §9.6.

Expressions MUST be deterministic and free of side effects. Evaluating an expression MUST NOT mutate machine state, emit effects, perform I/O or execute arbitrary host-language code. In an assignment, the action applies the write after the expression produces its value.

Implementations MUST resolve names, check types and apply the range rules in §9 before execution. They MUST reject unsupported syntax. A backend MUST preserve the expression’s SMAL meaning, including intermediate types and error behavior.

### 10.2 Operators and precedence

The table lists operators from highest to lowest precedence. Associativity determines grouping at equal precedence. Parentheses override grouping.

| Level | Operators | Associativity |
|---|---|---|
| 1 | Call `()`, indexing `[]`, field access `.` | Left |
| 2 | Unary `+`, `-`, `~` | Right |
| 3 | `*`, `/`, `%` | Left |
| 4 | Binary `+`, `-` | Left |
| 5 | `<<`, `>>` | Left |
| 6 | `&` | Left |
| 7 | `^` | Left |
| 8 | `\|` | Left |
| 9 | `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in` | Non-associative |
| 10 | `not` | Right |
| 11 | `and` | Left |
| 12 | `or` | Left |
| 13 | `value if condition else alternative` | Right |

Validation MUST enforce the following restrictions in addition to the type rules in §9.

- Comparisons and membership tests MUST NOT be chained. Write `a < b and b < c` instead of `a < b < c`.
- A bitwise expression used as a comparison operand MUST be parenthesized. For example, `(flags & mask) == mask` is valid for compatible flags, while `flags & mask == mask` is invalid.
- Logical operands and conditional tests MUST have type `bool`. Numeric values have no implicit truth value. Both shift operands MUST be integers.
- Expressions MUST NOT contain assignments, compound assignments, increment or decrement operators, pointer arithmetic or exponentiation. User-defined operator overloading is prohibited.

### 10.3 Evaluation order and short-circuiting

Evaluate operands from left to right unless the rules below specify otherwise. Arithmetic and bitwise operators evaluate both operands on successful execution. Logical operators always return `bool`.

| Expression | Required evaluation |
|---|---|
| `a and b` | Evaluate `a`. If false, return false without evaluating `b`. Otherwise return the value of `b`. |
| `a or b` | Evaluate `a`. If true, return true without evaluating `b`. Otherwise return the value of `b`. |
| `not a` | Evaluate `a` once and return its Boolean complement. |
| `a if condition else b` | Evaluate `condition` first. Evaluate only `a` when true or only `b` when false. |

Evaluate a transition’s guard references in declaration order. Stop at the first false result after applying any negation. This rule applies within one transition. Finding an enabled transition MUST NOT suppress evaluation of competing ordinary candidates under §4.

Validation MUST check all operands and branches, including those that runtime evaluation skips. For example, `false and (10 / 0 > 1)` fails validation under §9.6. For a runtime `uint8` variable `d` equal to zero, `d != 0 and (10 / d > 1)` returns false without division. Backends MUST preserve this behavior under optimization. Skipped expressions MUST NOT cause runtime errors.

### 10.4 Name resolution and namespaces

Identifiers are case-sensitive. Names MUST be unique within their namespace. The following namespace names are reserved and MUST NOT be redeclared.

| Namespace | Example | Access |
|---|---|---|
| `inputs` | `inputs.temperature` | Read-only |
| `context` | `context.attempts` | Read in expressions and write in actions |
| `outputs` | `outputs.motor_enabled` | Read in expressions and write in actions |
| `constants` | `constants.MAX_SPEED` | Read-only |
| `timers` | `timers.heartbeat` | Through timer operations |
| `states` | `states.Running` | Read-only state reference |

Resolve every reference at compile time. A qualified reference selects the named namespace or enumeration directly. Assignment destinations MUST explicitly name the `context` or `outputs` namespace. Expressions MUST qualify every input, output and context variable with `inputs.`, `outputs.` or `context.`, respectively, even when the name is unique. Constants and enum members MAY omit qualification only when they resolve unambiguously. State references MUST include the complete root-to-state path even when the leaf name is unique. For example, the explicit namespace form for a nested state is `states.Operating.Running`. Reject unknown and ambiguous names during validation. No namespace takes precedence over another. Adding a declaration MUST NOT silently redirect an existing reference.

When the expected enumeration type is known, restrict candidate enumeration members to that type (§9.8). This does not give an enum member precedence over a same-named variable. For example, a reference to `inputs.temperature` requires the prefix even if no other declaration uses `temperature`.

After resolving the base name, resolve each field or index against the preceding value’s declared type, as in `context.drive.motors[0].speed`. Expressions MUST NOT access arbitrary host-language attributes. Qualification does not grant additional access rights.

### 10.5 Minimal built-in library

The initial execution profile limits built-ins to essential arithmetic, conversion and collection operations. The following operations retain the semantics and restrictions defined in §9.

| Category | Operations | Reference |
|---|---|---|
| Integer arithmetic | `floor_div`, `ceil_div`, `mod` | §9.6 |
| Conversion | Checked conversions, explicit integer wrapping and saturation | §§9.3–9.5 |
| Collections | `len` and `capacity` for arrays and vectors, `fill` in array initializers | §9.9 |

Built-ins MUST be pure, deterministic and statically typed. They MUST use bounded storage and MUST NOT access hardware or mutate machine state. A backend MAY evaluate a call at compile time if it preserves the result, evaluation order and error behavior. Unsupported calls MUST produce a compilation diagnostic.

### 10.6 User-defined functions

A user-defined function MUST declare a unique name, explicitly typed parameters, a return type and exactly one expression. Parameters are immutable and local to the function. Function overloading, external bindings and direct or indirect recursion are prohibited.

Functions MUST be pure and deterministic. An expression MAY reference parameters, literals, enumeration members and compile-time constants, and call built-ins or other user-defined functions. Any runtime data, including inputs, context and outputs, MUST be supplied through explicit arguments. Qualifying a name does not grant access to machine state.

Validation MUST check argument count, argument types and the result type against the declared signature. Argument binding and return values follow the conversion and constraint rules of §9. Calls follow the evaluation rules of §10.3. An execution error propagates to the calling macrostep under §8.1.

A backend MAY inline functions or evaluate calls with compile-time arguments during compilation if it preserves evaluation order, results and error behavior.

## 11. Language versioning and compatibility

### 11.1 Version identity and declaration

New machine definitions MUST declare their language version as a string in the top-level `smal` mapping. The language version identifies the syntax, type system and execution semantics together. The top-level `version` remains the developer-assigned revision of the machine.

The following header illustrates the two independent identifiers.

```yaml
smal:
  language_version: "1.0.0"

machine: Turnstile
version: 2.3.1
```

A tooling release MAY support multiple language versions, and multiple tooling releases MAY implement the same language version. Workspace schema and tooling compatibility requirements are independent of the machine’s language declaration. Neither the workspace nor the loader may silently override or upgrade the declared semantics.

### 11.2 Language version numbering

Language releases follow Semantic Versioning. A declaration MUST identify a specific version with all three numeric components, `MAJOR.MINOR.PATCH`. Each component is a nonnegative decimal integer without leading zeros. Compare components numerically from left to right. Version ranges and abbreviated versions are invalid.

For stable releases beginning with `1.0.0`, apply the highest increment required by any change in the release. Reset less significant components to zero.

| Increment | Required change | Example |
|---|---|---|
| Major | A change invalidates a previously valid machine or changes its specified observable behavior. | Change transition precedence. |
| Minor | A backward-compatible addition or deprecation preserves existing valid machines and their specified behavior. | Add a built-in without changing existing name resolution. |
| Patch | A correction or clarification preserves existing syntax and specified behavior without adding features. | Correct a specification example to match an existing rule. |

A tooling fix that restores conformance to an unchanged specification does not require a language release.

### 11.3 Backward compatibility across language generations

Each tooling release MUST declare the language versions it supports. The supported set MAY span multiple major versions. A shared major version alone does not establish tooling support.

For a machine with a language declaration, tools MUST select the declared version before interpreting version-dependent constructs. Validation, simulation, verification and code generation MUST preserve that version’s syntax, type rules and observable behavior. Versions MAY share an implementation when it preserves these requirements. Generated artifacts MUST record the language version used.

For normal loading, if the declared version is unsupported, the tool MUST reject the operation and report the requested version and supported versions. It MUST NOT substitute a default or nearby version. Changing the declared language version requires explicit migration.

### 11.4 Unversioned machine definitions

Normal loading MUST reject a machine definition that omits `smal.language_version`. The diagnostic MUST identify the missing field and direct the user to explicit migration. Tools MUST NOT infer a language version from the machine revision, workspace or installed tooling, or select a legacy execution mode.

An explicit migration operation MAY inspect an unversioned definition to identify required changes and produce a versioned definition. The result MUST declare its target language version and pass validation under that version before migration can be reported as successful. Normal loading MUST leave the source file unchanged.

A malformed declaration is a validation error. A well-formed but unsupported version follows §11.3.

### 11.5 Forward compatibility and extension points

After selecting a supported language version under §11.3, tools MUST reject unknown fields at every level of the language schema and any construct or operation unavailable in that version. Workspace policies MUST NOT disable these checks. Diagnostics MUST identify the offending field or construct and its location. When possible, suggest a recognized spelling or identify the version that introduced the feature.

Only explicitly declared extension points permit open-ended data.

| Field | Permitted content |
|---|---|
| `metadata` | Arbitrary declarative annotations with no effect on machine execution. |
| `extensions` | A mapping from provider-qualified names such as `acme.testing` to provider-specific declarative data. |

Tools MAY preserve an unknown extension as opaque data without loading its provider. An unrecognized provider alone does not invalidate an otherwise valid definition. Extension data MUST NOT silently alter core execution semantics or bypass validation.

For example, `transitions[0].gaurd` MUST fail validation. A tool can suggest `guard`, but MUST NOT silently correct the spelling or execute the transition as unconditional.

### 11.6 Feature deprecation and removal

For stable language releases, a feature MAY be deprecated in a minor release. Deprecation MUST preserve the feature’s specified behavior. Use of a deprecated feature remains valid under every language version that supports it.

Tools MUST report use of a feature deprecated in the declared language version as a warning. The diagnostic MUST identify the feature, its source location, the version that deprecated it and the recommended replacement or migration path. Include the planned removal version when known. The warning alone MUST NOT invalidate a machine.

Removal requires a subsequent major language release. Before removal, maintainers MUST announce the deprecation and publish migration guidance covering the replacement and any behavioral differences. Provide automated migration where feasible. Migration remains explicit under §11.3.

Removing a feature from a new language version does not retire tooling support for earlier versions. Tools that support those versions MUST continue to implement the feature as originally specified.

### 11.7 Tooling support lifecycle

SMAL MUST publish a lifecycle status for each language generation. Each tooling release identifies the exact versions it supports under §11.3. Generations have no fixed retirement schedule.

| Status | Meaning |
|---|---|
| `experimental` | Available for development and evaluation. |
| `current` | Recommended for new projects. |
| `supported` | Fully supported for existing projects. |
| `deprecated` | Still supported. Tools MUST warn of planned retirement. |
| `retired` | Support has ended in current tooling. Normal loading MUST fail with a compatibility diagnostic. |

Before retirement, maintainers MUST deprecate the generation, announce retirement in advance and publish migration guidance. Once tooling reaches its first stable release, removing support requires a major **tooling** release. Publishing a new language generation does not automatically retire an earlier one.

Historical specifications MUST remain accessible. For each retired generation, SMAL MUST identify the last tooling release that supported it.

### 11.8 Assisted migration

Migration requires an explicit target language version and supports forward migration only. Tools MAY compose documented migration steps. A migration reader MAY inspect an unversioned or retired source when a supported migration path exists. This does not authorize normal loading or execution. If no path exists, report the unsupported source and target without changing any files.

By default, migration MUST produce a read-only analysis. The report MUST identify the source and target, distinguish automatic transformations from decisions requiring manual review, and support JSON output. Automatic transformations MUST have defined semantics. Tools MUST NOT guess how to resolve ambiguous behavioral changes.

| Mode | Required behavior |
|---|---|
| Default | Report proposed changes without writing files. |
| `--diff` | Preview proposed edits without writing files. |
| `--output PATH` | Write the validated result to a separate file. |
| `--apply` | Atomically replace the source with the validated result. |

Before writing a migrated definition, the tool MUST resolve all required review items, preserve the machine revision, metadata and extension data, set the target language declaration and validate the result under that version. Failed or incomplete migration MUST leave the source unchanged.

### 11.9 Workspace language policy

A workspace MAY contain machines from multiple language generations. The optional `settings.language` mapping governs machine language versions independently of `supported_smal_version`, which constrains the installed tooling.

```yaml
settings:
  language:
    supported_versions: ">=1.2.0,<3.0.0"
    default_version: "2.0.0"
```

- `supported_versions` MAY restrict the language versions permitted for execution within the workspace. Omission adds no workspace restriction. Tooling support under §11.3 is still required.
- `default_version` MAY specify an exact language version for newly created machines. When a range is present, the default MUST satisfy it. Scaffolding MUST write the selected version into the new machine’s `smal.language_version` field.

Neither setting overrides an existing declaration or supplies a missing one. Unversioned definitions still require explicit migration under §11.4.

An incompatible machine MUST remain discoverable and MUST NOT execute within the workspace. Workspace validation MUST identify each incompatible machine and explain the mismatch. A machine-level incompatibility alone MUST NOT prevent workspace activation, even when the machine is the configured default. An incompatible tooling release still prevents activation.

### 11.10 Plugin language compatibility

Plugin API compatibility and machine language compatibility are independent. A plugin MAY declare a supported language version range. Its capabilities and commands MAY narrow that range. An omitted declaration imposes no additional restriction.

Before invoking a machine-dependent operation, the host MUST check the machine’s declared language version against the intersection of tooling support, workspace policy and all applicable plugin, capability and command ranges. No contribution can widen an inherited range. Plugin inspection MUST expose declared and effective requirements.

If the check fails, the host MUST reject the operation before invoking its handler and return a structured diagnostic identifying the operation, declared language version and conflicting requirements. A language mismatch alone MUST NOT prevent plugin registration, workspace activation or use of machine-independent operations.

For example, a device plugin can connect and exchange messages even when its debugger cannot interpret the selected machine’s language version.

### 11.11 Generated artifacts and shared project runtime

The generator MUST supply a compatible runtime alongside the project’s machine-specific artifacts. Machines share runtime code while retaining independent instance state. The runtime MUST include only the features required by the project’s machines and preserve each machine’s declared language semantics. If a single runtime cannot satisfy those requirements, generation MUST fail with a diagnostic identifying the conflict.

Each generated machine MUST record its machine revision, declared language version, generator version, required runtime API version and machine definition fingerprint. The fingerprint identifies the generation input for traceability. A matching fingerprint alone does not establish that deployed firmware behaves correctly.

The runtime API is versioned independently of the language and generator. Generated code MUST diagnose incompatible runtime interfaces at compile time wherever the target permits.

Identical inputs and configuration under the same generator version MUST produce reproducible artifacts. Building and running the generated firmware MUST require no installed SMAL development tools. Installing newer tools MUST NOT replace a project’s runtime or regenerate its artifacts. Both operations require explicit action.

## 12. Open decisions

These issues remain unresolved for the first execution profile.

| Area | Decisions pending |
|---|---|
| Versioning | Pre-1.0 policy, prerelease identifiers, build metadata, runtime API compatibility rules and definition fingerprint format and inputs. |
| Expressions | Shift bounds and conditional result types. |
| Selection | Inherited fallback ties and ancestor conflicts spanning multiple regions. |
| Hierarchy | Completed composites without enabled successors. |
| Data | Explicit conversion syntax and conversion rounding, mixed floating-point promotion, derived type operations, `char8` semantics, string operations, vector mutation syntax, input naming and migration of opaque actions or expressionless guards. |
| Enumerations | Generated count value and membership, named zero flags with generated null, and automatic flag numbering after explicit values. |
| Bounds | Queue capacities and environmental assumptions for timing and liveness guarantees. |
