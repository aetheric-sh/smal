# Conformance scenarios

[Specification index](README.md) · Phase 1 draft

Compare expected traces, ordering and rollback across implementations.

## Turnstile

The [turnstile](format.md#turnstile-example) provides a baseline. Apply the rows in order.

| Input | Expected trace | Stable state |
|---|---|---|
| Initialization | Apply defaults without executing transitions | No active state |
| Startup | Enter Start, then take completion to Locked | Locked |
| PersonPassed | Unhandled | Locked |
| CoinInserted | Locked → Unlocked | Unlocked |
| CoinInserted | Unhandled | Unlocked |
| PersonPassed | Unlocked → Locked | Locked |

## Source spans

Use the [source coordinate rules](editing.md#source-span-coordinates). In these examples `\t`, `\r` and `\n` denote actual source characters.

| Source or operation | Expected span |
|---|---|
| Value in `machine: Turnstile` | (1, 10) to (1, 19) |
| Entire text `A😀\tB` | (1, 1) to (1, 5) |
| Entire text `A\r\nBC` | (1, 1) to (2, 3) |
| Insertion immediately after `A` | (1, 2) to (1, 2) |

## Canonical field ordering

| Setup | Expected result |
|---|---|
| Serialize equivalent machines with different root and nested schema key insertion orders | Both follow the same [schema order](editing.md#canonical-field-ordering). |
| Supply metadata and extension mappings containing nested keys `z` then `a` and a list `[z, a]` | Emit mapping keys in order `a`, `z` and keep the list unchanged. |
| Declare timers and regions in reverse alphabetical order | Preserve both sequences and their execution precedence. |

## Canonical quoting

| Setup | Expected result |
|---|---|
| Read the [canonical quoting example](editing.md#canonical-quoting) | Recover one apostrophe in the expression, one tab character and no trailing newline in the description. |
| Serialize literal strings containing `true`, `0ticks` or `123` | Double-quote each string to preserve its type. |
| Serialize multiline documentation with zero, one or two trailing newlines | Preserve the exact number of trailing newlines after reloading. |

## Canonical layout

| Input or rendered candidate | Expected canonical output |
|---|---|
| Scalar sequence with a complete flow line of 100 characters | Keep the sequence inline. |
| Same sequence with one extra character | Expand to block style with two-space indentation. |
| A sequence of one mapping or a mixture of scalar and mapping entries | Use a block sequence regardless of line length. |
| Empty sequence and empty mapping | Emit `[]` and `{}`. |
| The [layout example](editing.md#canonical-layout) | Separate states from transitions with one blank line. Encode as UTF-8 without BOM and end with one LF. |
| Final literal block ending in two content line breaks | Preserve both line breaks without adding another. |

## Identifier validation

| Setup | Expected result |
|---|---|
| Declare an identifier named `if`, `inputs`, `uint16` or `len` | Reject each declaration as reserved. |
| Declare `Len` and a context variable named `version` | Both pass language identifier checks. |
| Declare `start` and `Start` in the same namespace | Preserve both names. Check generated names for collisions separately. |

## Runtime namespaces

| Setup | Expected result |
|---|---|
| Declare `speed` once in each of `inputs`, `outputs` and `context` | Accept all three declarations. Each qualified reference resolves independently. |
| Declare `speed` twice within one runtime namespace | Reject the duplicate even if the types differ. |
| Read `speed` without a namespace when only `inputs.speed` exists | Reject the unqualified runtime reference. |

## Duration literals

| Setup | Expected result |
|---|---|
| Use `0ms` as a duration default and `0.0s` as a constant | Both represent zero ticks under either conversion policy. |
| Use `0ms` as a timer interval | Reject during validation. |
| Use `-1ms` or a bare integer as a duration default | Reject during validation. |
| Use `1.5ms` in a guard with a 1ms host tick | Round up to 2 ticks by default. Strict mode rejects the literal before startup. |

## Timestamp initialization

| Setup | Expected result |
|---|---|
| Load the [timestamp example](types.md#timestamp-initialization), then execute `SetReferenceTime` | The stored value changes from tick 0 to tick 1000. Logical time stays unchanged. |
| Compare `1000ticks` with `timestamp(1000)` under two different host resolutions | The values compare equal on each host. |
| Construct a timestamp from `18446744073709551615` | Accept the maximum unsigned 64-bit tick. |
| Use `18446744073709551616ticks`, `1.5ticks`, `timestamp(-1)` or `timestamp(1ms)` | Reject during validation. |
| Pass a signed integer input whose runtime value is negative to `timestamp` | Roll back the macrostep. |

## Clock initialization

Use a 1ms tick and a five-second timer started on entry.

| Setup | Expected result |
|---|---|
| Start without a timestamp | Startup reads tick 0. Deadline is tick 5000. |
| Start at tick 12000 | Guards and actions read tick 12000. Deadline is tick 17000. Reject a subsequent advance to 11999 without mutation. |
| Start at the maximum unsigned 64-bit tick | The deadline overflows. Restore initialized state at tick 0 with no pending wakeup. A retry at tick 100 succeeds with deadline 5100. |
| Reset after running at tick 12000 and restart at tick 20 | Discard the earlier schedule. The new deadline is tick 5020. |
| Supply a negative or out-of-range initial timestamp | Reject before executing startup actions. |

## Reading logical time

| Setup | Expected result |
|---|---|
| Advance to tick 350 with two timers due at 100 and 300 | Both handlers read tick 350, including during completion and internal dispatch. |
| Dispatch an external event without advancing time again | Guards and actions still read tick 350. Repeated reads leave the clock unchanged. |
| Use `now()` in a default, constant or pure function body, or call `now(1)` | Reject during validation. |
| Pass `now()` to a pure function accepting a timestamp from an action | The parameter receives the current logical timestamp. |

## Time arithmetic

Use timestamps at ticks 10 and 15 and durations of 2 and 5 ticks.

| Setup | Expected result |
|---|---|
| Subtract equal timestamps | Obtain a zero duration. Scheduling a timer with zero duration remains invalid. |
| Subtract tick 0 from tick `2^64 - 1` | Obtain the maximum duration without overflow. |
| Subtract tick 15 from tick 10 or a duration of 5 ticks from 2 ticks | Reject statically provable underflow. Otherwise roll back the macrostep. |
| Add one tick to the maximum duration | Report overflow without wrapping to zero. |
| Subtract the earlier timestamp from the later one | Duration of 5 ticks. |
| Add 5 ticks to the earlier timestamp in either operand order | Timestamp at tick 15. |
| Subtract 5 ticks from the later timestamp | Timestamp at tick 10. |
| Add the two durations or subtract the shorter from the longer | Durations of 7 and 3 ticks respectively. |
| Add two timestamps, subtract a timestamp from a duration or multiply a duration by 2 | Reject during validation. |
| Compare a timestamp with a duration or an integer | Reject even if the tick values coincide. |
| Add one tick to a runtime timestamp at the unsigned 64-bit maximum | Fail and roll back the macrostep. |

## Zero-valued flags

| Flag declaration | Expected result |
|---|---|
| No zero member and no generated null | Explicitly converting integer zero yields the empty set. |
| Generated null with no explicit zero | `null` names the empty set. |
| Automatic Read, explicit NoPermissions = 0, automatic Write | Read is 1 and Write is 2. With counting enabled, the count is 2. |
| Explicit zero with generated null, or two explicit zero members | Reject during validation. |

## Automatic flag numbering

| Members in declaration order | Expected result |
|---|---|
| Read, Write = 8, Execute, Delete | 1, 8, 2, 4 |
| Read, Write = 1, Execute | 2, 1, 4. Reserve the later explicit bit first. |
| Read, None = 0, Write = 2, Execute | 1, 0, 2, 4 |
| Two members with value 4, or one with value 3 | Reject duplicate or multi-bit declarations. |
| Eight automatic flags in `uint8` | Allocate 1 through 128 in powers of two. Reject a ninth flag without widening. |

## Enumeration counts

With `include_count: true`, check the following cases.

| Setup | Expected result |
|---|---|
| [MotorMode example](types.md#generated-count) with generated null | Count is 3. Reject assigning the count directly to a MotorMode variable. |
| Ordinary enum with explicit values 0, 10 and 50 | Count is 3. Integer 3 remains outside the enum. |
| Flags with explicit values 0, 1 and 4 | Count is 2. Bit 2 remains undeclared. |
| Ordinary `uint8` enum with all 256 values declared | Count is 256 without consuming a storage value. |

With `include_count` omitted or false, no count constant is generated.

## Byte operations

| Setup | Expected result |
|---|---|
| Complement the byte `0x00` | Obtain the byte `0xFF`. |
| Apply AND, OR and XOR to bytes `0xA5` and `0x0F` | Obtain bytes `0x05`, `0xAF` and `0xAA` respectively. |
| Shift the byte `0x81` left and right by 7 | Obtain bytes `0x80` and `0x01` respectively. |
| Shift a byte by a constant 8 or a byte-typed count | Reject during validation. |
| Combine a byte and a typed `uint8` with AND | Reject until the operands have compatible types through explicit conversion. |
| Add or order two bytes directly | Reject during validation. |
| Cast a byte to `uint8` and back | Preserve all eight bits. |

## Bitwise shifts

For each valid shift, verify that the result retains the left operand’s type.

| Left operand | Operation | Expected result |
|---|---|---|
| `uint8` 129 | `<< 0` | 129 |
| `uint8` 129 | `<< 1` | 2 |
| `uint8` 128 | `>> 7` | 1 |
| `int8` 1 | `<< 7` | −128 |
| `int8` −3 | `>> 1` | −2 |
| Any 8-bit integer | Constant count −1, 8 or 9 in either direction | Reject during validation. |
| Any 8-bit integer | Runtime count 8 inside `wrap` or `saturate` | Fail and roll back the macrostep. |

## Conditional result types

Check both branch orders. Changing the condition or assignment destination must leave the inferred type unchanged.

| Branches | Expected result |
|---|---|
| `uint8` and literal `0` | `uint8` |
| `uint8` and `uint16` | `uint16` |
| `int8` and `uint8` | `int16` |
| `float32` and `uint32` | `float64` |
| `uint64` and `int64` | Reject even with a constant condition. |
| `bool` and `uint8` | Reject. |
| Two members of `MotorMode` | `MotorMode` |
| Members of different enumeration types | Reject even with identical storage types. |

For a `uint8` input `d`, evaluate `10 / inputs.d if inputs.d != 0 else 0` with `d` equal to zero. Expect zero without division. Replacing the divisor with literal zero must fail validation even when that branch is unreachable.

## Mixed floating-point promotion

Check addition and comparison in both operand orders. Addition returns the common type. Comparisons use that type and return `bool`. Reject both operations if no common type exists.

| Left | Right | Common type |
|---|---|---|
| float32 | float32 | float32 |
| float32 | float64 | float64 |
| float32 | uint16 | float32 |
| float32 | uint32 | float64 |
| float64 | int32 | float64 |
| float64 | uint64 | Reject |

For a `float32` value of 16777216 and a `uint32` value of 16777217, equality must be false. Their sum must be exactly 33554433 in `float64`.

## Explicit conversions

| Expression or setup | Expected result |
|---|---|
| `cast(uint8, 256)` | Reject the constant overflow during validation. |
| `cast(uint8, inputs.speed)` with a `uint16` input of 256 | Fail the macrostep and roll back its writes. |
| `wrap(uint8, 256)` and `saturate(uint8, 256)` | Return 0 and 255 respectively. |
| `cast(inputs.speed, 1)` | Reject the runtime value in the type position. |
| `wrap(uint8, context.counter + 1)` with an unconstrained `uint64` counter | Reject the intermediate range during validation. |

## Conversion to floating-point types

Check the same source values at compile time and runtime. Powers of two in this table use mathematical notation.

| Source and destination | Expected result |
|---|---|
| Integers 16777217 and 16777219 cast to `float32` | The ties round to 16777216 and 16777220 respectively. |
| Integer 9007199254740993 cast to `float64` | Round to 9007199254740992. |
| `float64` value 1 + 2⁻²⁴ cast to `float32` | Round to 1.0. |
| `float64` values 2⁻¹⁴⁹, −2⁻¹⁵⁰ and −0.0 cast to `float32` | Produce the smallest positive subnormal, negative zero and negative zero respectively. |
| `float64` value 2¹²⁸ cast to `float32` | Reject at validation when known. Otherwise fail the macrostep. |

## Floating-point to integer conversion

Before casting, run these cases for both `float32` and `float64`. Verify the result type and inspect the sign bit of zero.

| Case | Expected result |
|---|---|
| Apply all three functions to 2.5 | Each result retains the operand type. |
| Apply all three functions to −0.0 | Each result is negative zero. |
| Apply `round` to −0.5 or `ceil` to −0.25 | Both results are negative zero. |
| Pass a typed integer to any rounding function | Reject during validation. |

Each result column below gives the value after casting to `int32`. The first uses `cast(int32, x)` directly. The others apply the named function first.

| x | Direct | round | floor | ceil |
|---:|---:|---:|---:|---:|
| 12.7 | 12 | 13 | 12 | 13 |
| 12.5 | 12 | 12 | 12 | 13 |
| 13.5 | 13 | 14 | 13 | 14 |
| -12.7 | -12 | -13 | -13 | -12 |
| -12.5 | -12 | -12 | -13 | -12 |
| -13.5 | -13 | -14 | -14 | -13 |

For `uint8`, a direct cast of −0.75 yields 0 and a direct cast of 255.75 yields 255. Applying `floor` before the first cast or `ceil` before the second causes a range error.

## ASCII characters

| Setup | Expected result |
|---|---|
| Decode the [character defaults](types.md#ascii-characters) | Obtain ASCII codes 44, 10, 9 and 0 in order. |
| Supply `""`, `"AB"` or `"é"` as a character | Reject each during validation. |
| Convert integer codes 0, 127 and 128 to `char8` | Accept 0 and 127. Reject constant 128. |
| Pass a runtime code of 255 to `cast(char8, inputs.code)` | Roll back the macrostep. |
| Compare characters A and a | A sorts first because 65 is less than 97. |
| Add an integer directly to a character or shift a character | Reject during validation. |
| Use `"\0"` as a character and as string content | Accept the character and reject the string. |

## String indexing

| Setup | Expected result |
|---|---|
| Read index 4 of `"ready"` | Return the `char8` character y. |
| Run the [replacement example](actions.md#string-character-replacement) with defaults | Obtain `"Ready"` with length 5 and capacity 8. |
| Read or write index 5 of that result, or index 0 of an empty string | Reject known violations or roll back on runtime failure. |
| Replace a character with a literal NUL | Reject during validation. |
| A runtime `char8` replacement evaluates to NUL | Roll back the macrostep, including earlier writes. |

## String comparisons

| Expression | Expected result |
|---|---|
| `"ABC" == "ABC"` | `true` |
| `"ABC" == "abc"` | `false` |
| `"ABC" < "ABD"` | `true` |
| `"ABC" < "ABCD"` | `true` |
| `"Z" < "a"` | `true` |
| `"10" < "2"` | `true` |
| `"" < "A"` | `true` |

For identical content stored in `string<4>` and `string<16>`, expect `==`, `<=` and `>=` to be true and `!=`, `<` and `>` to be false. Reject a comparison between a typed `char8` and a typed string even if both hold one character.

## String assignment

| Source and destination | Expected result |
|---|---|
| A 17-character literal assigned to `string<16>` | Reject during validation. |
| A `string<32>` with runtime length 5 or 16 assigned to `string<16>` | Copy all characters and terminate with NUL. Capacity remains 16. |
| A `string<32>` with runtime length 17, 20 or 32 assigned to `string<16>` | Roll back the macrostep, including earlier writes. Preserve the previous destination content. |
| A concatenation of capacity 26 and actual length 13 assigned to `string<16>` | Copy all 13 characters. Capacity remains 16. |

## Substring extraction

Use a `string<8>` input `inputs.message` containing `"ABCDE"` and an integer input `inputs.count`.

| Expression | Expected result |
|---|---|
| `substr(inputs.message, 1, 3)` | `"BCD"` with capacity 3. |
| `substr(inputs.message, 1, inputs.count)` with count 3 | `"BCD"` with capacity 8. |
| `substr(inputs.message, 5, 0)` | Empty string with capacity 0. |
| `substr("", 0, 0)` | Empty string. |
| `substr("ABCDE", 6, 0)` or a negative literal start or count | Reject during validation. |
| `substr(inputs.message, 4, inputs.count)` with count 2 | Roll back because the range exceeds the current length despite spare capacity. |

## String concatenation

| Setup | Expected result |
|---|---|
| Run the [message example](types.md#string-concatenation) with status `"Ready"` | Obtain `"Status: Ready"`, length 13, capacity 26. |
| Fill both variables to capacity | The result holds 26 characters plus one terminating NUL. |
| Pass two empty string variables of capacities 8 and 16 | The result has length zero and capacity 24. |
| Supply one operand, a `char8` operand or a literal containing NUL | Reject the call during validation. |

## Collection indexing

| Setup | Expected result |
|---|---|
| Run the [computed index example](actions.md#vector-operations) with samples `[10, 20, 30]` and position 1 | Obtain `[10, 30]`. Each access evaluates its index once. |
| Index a collection with `true` or `1.0` | Reject the index type during validation. |
| Read element −1 or 4 of a four-element array | Reject either literal index during validation. |
| Index a matrix with a valid row but a runtime column equal to that row’s length | Roll back the macrostep. |
| A runtime row index is out of bounds | Fail before evaluating the column expression. |

## Vector operations

| Setup | Expected result |
|---|---|
| Remove index 1 from `[10, 20, 30]` | Obtain `[10, 30]` with unchanged capacity. |
| Clear a vector twice | Both operations succeed. Length is zero and capacity is unchanged. |
| Replace or remove the element at the current length | Reject a known violation or roll back a runtime failure, even with spare capacity. |
| Append to a vector with one slot left, then append again in the same macrostep | If detected at runtime, roll back both appends and any other provisional writes. |
| Apply `append`, `remove_at` or `clear` to an array or input | Reject during validation. |

## Prerelease language versions

| Case | Expected result |
|---|---|
| Compare `1.0.0-beta`, `1.0.0-beta.2`, `1.0.0-beta.10`, `1.0.0-beta.a`, `1.0.0-rc.1` and `1.0.0` | Strictly increasing precedence in the listed order. |
| Declare `1.0.0-preview-x.0` | Accept the syntax. Check tooling support separately. |
| Declare `1.0.0-`, `1.0.0-beta..1`, `1.0.0-rc.01` or `1.0.0-beta_1` | Reject malformed identifiers. |
| A machine declares `1.0.0-rc.1` and tooling supports only `1.0.0` | Reject normal loading without modifying the declaration. |

## Experimental language releases

Assume a feature exists in `0.1.0` and is removed in `0.1.1`. Use a machine that declares `0.1.0` and uses the feature.

| Tool support | Expected result |
|---|---|
| Both versions | Load with the original behavior. Preserve the declaration. |
| Only `0.1.1` | Reject normal loading and report both the requested and supported versions. Leave the source unchanged. |

## Guard migration

| Setup | Expected result |
|---|---|
| A legacy guard lacks an expression | Propose a Boolean input and expression. Block writes until reviewed. |
| The proposed name matches an existing input | Flag the collision. Do not silently bind the guard. |
| The developer supplies a valid alternative using existing inputs | Keep the guard name, omit the proposed input and validate the complete machine before writing. |

## Execution cases

A rollback retains diagnostic trace entries for provisional work. Unless otherwise specified, competing transitions have the same source.

| Setup | Expected result |
|---|---|
| Two true guards with omitted priorities and one fallback for the same event | Ambiguity at priority 0 before any write |
| Enabled priorities 10, 10 and 100 in any order | The transition at 100 wins |
| Enabled priorities 100, 100 and 10 with a fallback | Report the two transitions at 100 before any write |
| Disabled transition at 100 and enabled transition with omitted priority | The transition at 0 wins |
| A sensor changes during dispatch | Internal events still read the original sample. The next external dispatch uses its own snapshot |
| A transition sets `ready` to true and enters B | B’s completion guard sees the updated context and the original inputs |
| A guard evaluation fails with a fallback available | Fail before executing any action or fallback |
| All ordinary guards false and one fallback applies | Select that fallback. |
| Parent and active child have applicable fallbacks and no ordinary candidate is enabled | Select the child fallback in either declaration order. Repeat with completion triggers. |
| Only the parent has an applicable fallback and all ordinary candidates are disabled | Select the inherited parent fallback. |
| An ordinary parent transition at priority −1 is enabled alongside a child fallback | Select the ordinary parent transition. |
| In Counting, an internal Increment raises the counter from 9 to 10. A completion transition to Complete requires a count of 10 | Check completion without re-entering Counting. Reach Complete in the same macrostep |
| A new input snapshot would enable completion, but the dispatched event is unhandled | Trace the unhandled event and stay in the current state without checking completion |
| Internal event handler increments `x` from 0, then assigns `y = x` | Both become 1 without re-entry |
| Set an output and emit a notification, then process an unhandled event in the next macrostep | The output persists. The notification appears only in the first result |

## State and region names

| Setup | Expected result |
|---|---|
| A region named `Network` contains a state named `Network` | Resolve `Operating.Network.Network` to the state. Reject `Operating.Network` as a transition endpoint. |
| Two different composites each declare a `Network` region | Accept both regions. Resolve each path from its root state. |
| Two regions of the same composite share a name | Reject the duplicate even if their states differ. |
| Two states in the same region share a name | Reject the duplicate even if their numeric IDs differ. |

## State ID assignment

Use the [concurrent regions example](states.md#concurrent-regions) with root states `Start` (initial), `Idle`, `Operating` and `Shutdown` in that order. Check [numeric identifiers](format.md#numeric-identifiers) in two runs.

| State in traversal order | All implicit | Shutdown reserves ID 4 |
|---|---:|---:|
| `Start` | 1 | 1 |
| `Idle` | 2 | 2 |
| `Operating` | 3 | 3 |
| `Operating.Network.Start` | 4 | 5 |
| `Operating.Network.Connecting` | 5 | 6 |
| `Operating.Monitoring.Start` | 6 | 7 |
| `Operating.Monitoring.Sampling` | 7 | 8 |
| `Shutdown` | 8 | 4 |

## Completed composites

Assume `Operating` reaches a nested final state while its completion guard is false.

| Case | Expected result |
|---|---|
| No internal events remain | Reach stability with Operating active and completed. Its parent does not complete automatically. |
| An unhandled event supplies inputs that would enable the guard | Keep waiting without reevaluating completion. |
| An internal transition on Operating enables the guard | Recheck completion after the microstep and take the enabled transition before queued events. |
| An ancestor handles an event by exiting Operating | Clear the completion record. Later reentry follows the normal entry path. |
| Only one concurrent region reaches final | That region stops handling events. Other regions continue until all required regions complete. |
| A root final state is reached | Finish gracefully without waiting for an event. |

## Sequential composites

Use the [Operating hierarchy](states.md#state-declarations-and-nesting) and its [initial transitions](states.md#state-names-and-references).

| Setup | Expected result |
|---|---|
| Remove the direct initial child and target only descendants | Reject the composite, even if a nested composite has its own initial child. |
| Declare two direct initial children | Reject the composite regardless of declaration order. |
| Target `Operating` from `Idle` | Enter `Operating` and follow `BeginOperation` to `Running`. |
| Target `Operating.Paused` from `Idle` | Enter `Operating` and `Paused` without taking the initial transition. |

## Ancestor and regional conflicts

Use the [Fault example](transitions.md#ancestor-and-regional-conflicts). Repeat each case in every transition declaration order. Keep Network first in the region sequence.

| Priorities (exit, Network, Monitoring) | Expected result |
|---|---|
| 10, 20, 5 | Network eliminates the exit. Both regions execute. |
| 21, 20, 5 | Only the exit to Shutdown executes. |
| 20, 20, 5 | The deeper Network source wins the priority tie. Both regions execute. |
| 10, 20, 20 | Equally ranked independent transitions execute together. |
| 10, 5, 20 | Monitoring eliminates the exit. Network still executes first. |
| 10, 20, 5 with another competing Monitoring transition at 5 | Report ambiguity before any action, including Network actions. |

## Fork execution

| Setup | Expected result |
|---|---|
| A competing transition outranks the incoming transition to a fork | Take the winner without executing any fork branch. |
| Run the [fork example](states.md#fork-execution) in both branch declaration orders | Execute Network then Monitoring, once each. Activate both targets in one macrostep. |
| Add `evt`, `guards: []`, `priority: 0` or `fallback: false` to an outgoing branch | Reject each case during validation. |
| Two branches write the same output or explicitly operate on the same timer | Report a regional conflict and roll back the macrostep. |
| Monitoring fails after Network and the incoming transition stage effects | Restore the pre-dispatch configuration and discard all staged effects. |

## Join execution

| Setup | Expected result |
|---|---|
| Network fails the guard in the [join example](states.md#join-execution) | No Network arrival or connection action. |
| Network arrives in one macrostep and Monitoring in the next | Run each arrival action once and finalize once after the second arrival. |
| Both regions arrive on the same event | Run arrival actions in region order before a single outgoing transition. |
| The outgoing transition lacks a target or declares `evt`, `guards`, `priority` or `fallback` | Reject each case before execution. |
| Exit and reenter the composite after only Network arrives | Monitoring alone cannot release the join on reentry. |
| Finalization fails after Network committed an earlier arrival | Restore Network’s arrival. Roll back Monitoring’s arrival and the failed finalization. |

## Waiting regions

Use the [join example](states.md#join-execution) with Network arriving first.

| Case | Expected result |
|---|---|
| Network exits Connected with a scoped timer | Run the exit action once, cancel the timer and retain committed context and output changes. |
| Query state activity after arrival | Connected is inactive. Operating remains active. Network has no final-state credit. |
| Dispatch NetworkReady again while Monitoring continues | Network takes no local transition and records no duplicate arrival. Monitoring remains eligible. |
| An ancestor handles an event that exits Operating | Clear the pending arrival without repeating Connected’s exit action. |
| The first arrival fails after a provisional exit | Restore Connected, its scoped timer and the pre-arrival join progress. |

## Concurrency and effects

| Setup | Expected result |
|---|---|
| On Tick, one region exits Connected and clears an output while another tests both | Both tests see the pre-selection values. The next completion check sees the exit and cleared output. |
| A guard queries a region, pseudostate or timer | Reject the guard during validation. |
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

## Concurrent timer operations

Use two active regions and a shared unscoped timer. On conflict, verify the diagnostic identifies the timer, both region paths and their operations. Restore the pre-macrostep configuration without publishing scheduling changes.

| Setup | Expected result |
|---|---|
| One region starts the timer and the other stops it in one microstep | Conflict, regardless of initial timer state or region order. |
| Both regions start an active timer, stop an inactive timer or restart the same timer | Conflict in all three cases. |
| One region starts and then stops the timer | Apply both operations in order. The timer ends inactive. |
| Different regions operate on the same timer in successive microsteps | No regional write conflict. |
| Both regions operate on different timers | No regional write conflict. |
| A scoped timer starts automatically and an entry action stops it | Apply lifecycle ordering. The timer ends inactive. |

## Logical time

| Setup | Expected result |
|---|---|
| At tick 1000, start timers due at 1100 and 1500 | Request one wakeup at 1100. Canceling the first timer in a successful dispatch reschedules it for 1500 |
| A dispatch stages an earlier timer and then fails | Restore the previous timer configuration without calling either scheduler hook |
| Repeated timestamp followed by a backward timestamp | Accept the repeat. Reject the backward timestamp without mutation. |
| A periodic deadline exceeds the unsigned 64-bit maximum | Report overflow, restore the failed expiration and preserve accepted time and earlier commits. |
| Three timers due together, second fails, host retries at the same time | First commits once, second retains its deadline until successful retry, third remains pending until then. No duplicate effects. |

## Lifecycle and failure

| Setup | Expected result |
|---|---|
| Startup stages an output and then encounters a runtime division by zero | Restore initialized values, publish no effects and allow an explicit startup retry |
| Explicit stop supplies a changed input with child and parent active | Both exit actions see the new value and unchanged logical time. |
| Stop omits a required input or supplies an invalid value | Reject before exit actions. Preserve the running configuration, timers and outputs. |
| A timer expiration reaches root final | Exit actions read the expiration snapshot without a second host sample. |
| Terminate immediately on a machine with declared inputs | Accept without a snapshot and skip exit actions. |
| The host calls `stop()` on an input-free machine with a child and parent active | Execute child exit actions before parent exit actions. A failure restores the pre-shutdown configuration |
| An output defaults to false and is true when the host calls `terminate()` | The output remains true until `reset()` restores false |
| A successful graceful exit action changes one of two outputs | Preserve the new value and leave the other output unchanged |
| A transition emits A and a graceful exit action emits B before root completion | Deliver A then B on success. If shutdown fails, deliver neither |
| A transition emits A and enters `terminal` in the same macrostep | Trace A as discarded. Preserve the resulting outputs |
| One region enters `terminal` while another region is active | End both regions without additional exit actions and cancel all timers |
