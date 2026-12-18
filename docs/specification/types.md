# Types and constraints

[Specification index](README.md) · Phase 1 draft

Check representations, collections, enumeration membership and value constraints.

## Type categories

| Category | Types | Meaning |
|---|---|---|
| Fundamental | `bool` | The two logical values true and false, distinct from integers. |
| Fundamental | `int8`, `int16`, `int32`, `int64` | Signed two’s complement integers of the indicated width. |
| Fundamental | `uint8`, `uint16`, `uint32`, `uint64` | Unsigned integers of the indicated width. |
| Fundamental | `float32`, `float64` | IEEE 754 binary32 and binary64, respectively. |
| Derived | `byte`, `char8` | A raw octet and an ASCII character stored in eight bits, respectively. |
| Derived | `duration`, `timestamp` | An elapsed interval and an instant on the logical clock, respectively. |
| Composite | `array<T, N>`, `vector<T, N>`, `string<N>`, `struct` | Fixed-length arrays, bounded vectors, null-terminated ASCII strings and records with named fields. |
| User-defined | Enumerations, aliases and constrained types | Named value sets, alternate type names and restrictions on admissible values. |

For width *w*, signed integers range from `-2^(w-1)` through `2^(w-1) - 1`. Unsigned integers range from 0 through `2^w - 1`. Both ranges include their endpoints.

## Representation and portability

Validation and expression evaluation MUST preserve derived type identity even when two types share a storage representation. For example, a timestamp and a duration represent different quantities even if both store integer ticks.

All storage requirements MUST be statically bounded. Machine definitions MUST NOT expose pointers, references or platform-dependent types such as native C `int`, `long` or `size_t`. A backend MUST reject any type it cannot represent faithfully.

## Enumerations

Each enumeration defines a distinct type. Its fixed-width integer `storage_type` defaults to `uint8`. Member names and numeric values MUST be unique within the enumeration, and each value MUST fit the storage type. A qualified reference such as `MotorMode.Idle` identifies a member directly. An unqualified reference is valid only when its enumeration is unambiguous.

Assignment and equality comparisons require the same enumeration type. Ordering and arithmetic are prohibited. Integer conversions MUST be explicit and checked under [Conversions](numbers.md#conversions). Conversion from an integer also requires a valid value of the destination enumeration.

**Ordinary enumerations.** Only member values are valid. The first omitted value defaults to zero if it is the first member. Each subsequent omitted value increments the preceding value by one. With `include_null`, reserve zero for the generated `null` member and skip zero during automatic assignment. Bitwise operations are prohibited.

**Flag enumerations.** With `flags: true`, each nonzero member represents one bit. Assign omitted values using the [lowest available bit](#automatic-flag-numbering). Zero denotes the empty set. Bitwise union (`|`), intersection (`&`) and symmetric difference (`^`) require operands of the same flag type and preserve that type. A combination is valid exactly when it fits the storage type and contains no undeclared bits.

For example, if `Permissions` declares only `Read = 1` and `Write = 2`, the integer 3 converts to their union. Conversion of 4 fails because that bit is undeclared.

The options `include_null` and `include_count` reserve the corresponding generated names.

### Automatic flag numbering

1. Check all explicit nonzero values before assigning any automatic member. Each must be a distinct power of two representable by `storage_type`. Reserve those bits regardless of declaration order.
2. Visit automatic members in declaration order. Assign each the lowest unused power of two that fits the storage type, starting at 1. A [zero-valued member](#zero-valued-flags) consumes no bit.
3. Reject the declaration if no bit remains. Never widen the storage type implicitly.

For example, given Read, Write = 8, Execute and Delete in that order, assign 1, 8, 2 and 4 respectively. A combination such as 3 may be a valid runtime value even though it cannot declare a single flag.

### Zero-valued flags

Zero is always a valid flag value representing the empty set, even when unnamed. A flag enumeration MAY declare one explicit zero-valued member or generate `null` with `include_null: true`. Validation MUST reject multiple explicit zero members and any explicit zero combined with generated `null`.

A named zero consumes no bit, leaves automatic flag numbering unchanged and contributes nothing to the [generated count](#generated-count). For example, inserting `NoPermissions = 0` between automatically numbered `Read` and `Write` leaves their values at 1 and 2.

### Generated count

Only `include_count: true` exposes `EnumName.count` as a compile-time integer constant. For ordinary enums, count all explicitly declared members, including an explicit zero. For flag enums, count only explicitly declared nonzero flags. Exclude generated names in both cases.

```yaml
types:
  - name: MotorMode
    kind: enum
    include_null: true
    include_count: true
    values: [Idle, Running, Faulted]

constants:
  - name: MODE_COUNT
    expr: MotorMode.count
```

Here `MotorMode.count` equals 3. Although `MotorMode.Faulted` also has numeric value 3, the count has integer type and cannot be assigned directly to a `MotorMode` variable. It consumes no storage value or flag bit, has no effect on membership and is independent of the enum’s storage width.

## Arrays and bounded vectors

Both collection types store elements of type `T` with a compile-time capacity `N`. Storage MUST be statically bounded. Neither type requires dynamic allocation.

| Type | `len(x)` | `capacity(x)` | Length changes |
|---|---|---|---|
| `array<T, N>` | Always `N` | `N` | Prohibited |
| `vector<T, N>` | Current element count, from 0 through `N` | `N` | Append, remove and clear within capacity |

[Index expressions](expressions.md#collection-indexing) MUST produce integers satisfying `0 <= i < len(x)` for both reads and writes. For example, a vector of length 3 and capacity 8 permits indices 0, 1 and 2. Writing index 3 does not append an element. See [vector operations](actions.md#vector-operations) for mutation syntax. Negative indices are invalid.

Validation MUST reject statically provable bounds violations. A runtime bounds violation, including an append to a full vector, MUST trigger macrostep rollback under [Commit and failure](execution.md#commit-and-failure).

Collections have value semantics. Mutating a copy leaves the original unchanged. Element assignments follow [Conversions](numbers.md#conversions). Implicit conversion between arrays and vectors is prohibited. Nested arrays represent multiple dimensions, with each index checked independently. In an array initializer, `fill(value)` initializes all `N` elements to the supplied value.

## Duration literals

A nonnegative integer or decimal immediately followed by one case-sensitive unit suffix has type `duration`. Supported suffixes are `ns`, `us`, `ms`, `s`, `min` and `h`. Use this syntax in constants, defaults and expressions. Reject negative durations and compound literals such as `1min30s`. A bare integer, including zero, cannot implicitly represent a duration.

```yaml
constants:
  - name: RETRY_DELAY
    type: duration
    value: 250ms

context:
  - name: elapsed
    type: duration
    default_value: 0ms

guards:
  - name: IsExpired
    expr: context.elapsed >= 1.5s
```

Preserve literal values exactly during parsing. Apply the [host tick conversion policy](clock.md#duration-conversion) when the clock resolution is known. All zero durations convert to zero ticks. [Timer intervals](timers.md#duration-literals) must be strictly positive.

## Timestamp initialization

Use a nonnegative integer followed immediately by `ticks` for a timestamp literal. In expressions, `timestamp(n)` constructs a timestamp from an integer count of absolute logical ticks. Both forms accept values from 0 through `2^64 - 1` inclusive. Bare integers do not implicitly initialize timestamps.

```yaml
context:
  - name: last_update
    type: timestamp
    default_value: 0ticks

actions:
  - name: SetReferenceTime
    operations:
      - set: context.last_update
        expr: timestamp(1000)
```

The action stores the same instant as `1000ticks`. Its physical time depends on the host tick resolution. Neither form reads or advances the machine clock, and neither uses duration rounding. Reject fractional counts, noninteger constructor arguments and statically known range violations. An out-of-range runtime argument [rolls back the macrostep](execution.md#commit-and-failure).

## Duration and timestamp arithmetic

A `timestamp` identifies an instant on the [logical clock](clock.md#logical-time). A `duration` measures a nonnegative interval. Both types use unsigned 64-bit logical ticks, ranging from 0 through `2^64 - 1` inclusive. They retain distinct type identities. Zero is a valid duration. Timer scheduling requires a strictly positive interval.

Subtracting equal timestamps yields zero. Subtracting a later timestamp from an earlier one underflows. The same rule applies when subtracting a larger duration from a smaller one. Check the mathematical result before storing it. Never wrap or saturate a time value.

The following table lists all permitted arithmetic operations on these types.

| Left operand | Operator | Right operand | Result |
|---|---|---|---|
| duration | + | duration | duration |
| duration | - | duration | duration |
| timestamp | + | duration | timestamp |
| duration | + | timestamp | timestamp |
| timestamp | - | duration | timestamp |
| timestamp | - | timestamp | duration |

For example, `context.current_time - context.start_time` yields a duration when both operands are timestamps. Adding that duration to the start time yields a timestamp. Adding two timestamps, subtracting a timestamp from a duration and scaling an interval by a number are invalid.

Equality and ordering require two timestamps or two durations and return `bool`. Implicit conversions between these types or between either type and integers are prohibited.

Check each result against its type’s range. Reject statically provable overflow and underflow during validation. Runtime violations [roll back the macrostep](execution.md#commit-and-failure). The positive interval requirement for [timer declarations](timers.md#duration-literals) applies specifically to scheduling.

## Bytes

A `byte` represents one raw octet from `0x00` through `0xFF`. Assignment between bytes preserves all eight bits. Equality and inequality between bytes return `bool`.

- Complement (`~`) inverts all eight bits. AND (`&`), OR (`|`) and XOR (`^`) require two byte operands. Each result is a `byte`.
- [Shifts](numbers.md#bitwise-shifts) take a byte on the left and an integer count from 0 through 7 on the right. Both directions fill vacated positions with zeros and return a `byte`.
- Converting between `byte` and `uint8` requires an explicit `cast`. Convert bytes to integers before arithmetic or ordering comparisons.

For example, with a byte input `inputs.status_byte` and a `uint8` mask `context.mask`, use `inputs.status_byte & cast(byte, context.mask)`. To compare the input numerically, use `cast(uint8, inputs.status_byte) > 127`.

## ASCII characters

`char8` is a distinct type with ASCII codes 0 through 127 inclusive. Where `char8` is expected, a text literal MUST decode to exactly one ASCII character. Escapes count as their decoded characters. NUL is valid as a standalone character but prohibited in [string content](#strings).

```yaml
context:
  - {name: delimiter, type: char8, default_value: ","}
  - {name: newline, type: char8, default_value: "\n"}
  - {name: tab, type: char8, default_value: "\t"}
  - {name: terminator, type: char8, default_value: "\0"}
```

Equality and ordering between two `char8` values use their ASCII codes. Use [explicit casts](numbers.md#explicit-conversion-syntax) to convert between characters and integers. For example, `cast(uint8, context.newline)` yields 10 and `cast(char8, 65)` yields the character A. Check both the ASCII range and the destination’s constraints. Reject invalid constants during validation and roll back the macrostep on runtime violations.

Neither `byte` nor `uint8` is implicitly interchangeable with `char8`. Arithmetic and bitwise operations, including shifts, require explicit conversion to an integer first.

## Strings

A `string<N>` holds at most `N` ASCII characters followed by a mandatory zero byte (NUL). The capacity `N` MUST be a compile-time constant. Storage reserves `N + 1` bytes. Neither the length nor the capacity includes the terminator.

Each content byte MUST lie in the range `0x01` through `0x7F`. The first NUL marks the end of the string. The empty string begins with NUL. An embedded NUL in a literal or other explicitly sized text value is invalid.

Validation MUST reject statically known encoding and capacity violations. A violation during execution MUST trigger rollback under [Commit and failure](execution.md#commit-and-failure). Implementations MUST NOT silently truncate text.

For example, `string<4>` can hold `"SMAL"` as `53 4D 41 4C 00` in hexadecimal. Both `"SMAL!"` and `"café"` are invalid for this type.

### String comparisons

The operators `==`, `!=`, `<`, `<=`, `>` and `>=` compare two strings and return `bool`. Compare content in order using case-sensitive ASCII codes, independent of host locale. The first differing character determines order. If one string is a proper prefix of the other, the shorter string sorts first.

Equal content compares equal across capacities. Ignore the terminating NUL and unused storage. Never interpret digits numerically or implicitly convert between `char8` and a string. When both operands are text literals, compare them as strings.

### String assignment

Assigning a string to `string<N>` requires the source content length to be at most `N`, excluding the terminator. A larger source capacity alone is valid. This rule also applies to [concatenation results](#string-concatenation).

- If the content is provably too long, reject the assignment during validation.
- If the content is guaranteed to fit, no runtime capacity check is required.
- Otherwise, check the actual length before writing. Excess length fails the entire macrostep under [commit and failure](execution.md#commit-and-failure).

A successful assignment copies the full content, preserves the destination capacity and maintains the terminating NUL. For example, a `string<32>` containing `"Ready"` fits in a `string<16>` destination. The destination then has length 5 and capacity 16.

### String indexing

For a `string<N>` value `s`, `len(s)` counts the current content characters and `capacity(s)` returns `N`. Both exclude the terminating NUL. An indexed read returns a [char8](#ascii-characters). Apply [collection indexing](expressions.md#collection-indexing) to reads and writes. Only indices satisfying `0 <= i < len(s)` are valid. The terminator and unused capacity are inaccessible. An empty string has no valid index.

An [indexed assignment](actions.md#string-character-replacement) replaces one existing character with a non-NUL `char8`, preserving length and capacity. Reject statically provable violations during validation. Runtime violations roll back the macrostep.

### Substring extraction

`substr(s, start, count)` returns exactly `count` characters from string `s`, starting at zero-based position `start`. For example, `substr("ABCDE", 1, 3)` returns `"BCD"`.

Both positions and counts must be integer expressions. Check `0 <= start <= len(s)` first, then `0 <= count <= len(s) - start`. This avoids overflow when checking the end of the range. A zero count returns the empty string, including at the end of the source. Reject statically provable violations during validation. Otherwise an invalid range [rolls back the macrostep](execution.md#commit-and-failure).

When the count is known at compile time, the result capacity equals that count. A constant zero count needs only the terminating NUL. For a runtime count, the result inherits the source capacity. Both cases permit static allocation.

### String concatenation

`concat(a, b, ...)` takes at least two strings and returns their contents in argument order. String literals are valid operands. Reject non-string operands and embedded NUL characters. Only the result’s final terminator is stored after the combined content.

The result type is `string<N>`, where `N` is the sum of the operands’ declared capacities. Each literal contributes its decoded content length. The current length is the sum of the current operand lengths. This bound permits static allocation. Assignment MUST never silently truncate the result.

```yaml
context:
  - {name: prefix, type: string<8>, default_value: "Status"}
inputs:
  - {name: status, type: string<16>}
outputs:
  - {name: message, type: string<26>, default_value: ""}
actions:
  - name: UpdateMessage
    operations:
      - set: outputs.message
        expr: 'concat(context.prefix, ": ", inputs.status)'
```

With `inputs.status` equal to `"Ready"`, the result is `"Status: Ready"`. Its length is 13 and its capacity is 26 (8 + 2 + 16). Storage includes one additional byte for the terminator.

## Structures

A structure is a named type with uniquely named fields. Distinct structure declarations define distinct types, even when their fields are identical. Fields MAY contain any statically bounded type, including nested structures and collections. Validation MUST reject direct and indirect recursion, including cycles through collection elements. Structures cannot declare methods or inherit from other types.

Each field MUST have a value before execution begins. A field declaration MAY supply a default for use when an initializer omits that field. Field access uses dot notation, as in `context.drive.motors[0].speed`. Field assignments follow [Conversions](numbers.md#conversions).

Whole-structure assignment requires the same structure type and copies every field by value. Subsequent changes to a nested field in the copy MUST leave the original unchanged. Two values of the same structure type are equal exactly when all corresponding fields compare equal. Ordering comparisons are prohibited.

Backends MAY choose alignment, padding and field layout unless an explicit interoperability or serialization contract specifies them. Padding bytes MUST NOT affect equality.

## Literals and constants

A constant is an immutable compile-time binding. Each declaration MUST specify a name and exactly one of `value` (a literal) or `expr` (a constant expression). A string in `value` is literal text. The optional `type` declares the destination type. The optional `description`, `unit` and `radix` fields are metadata and MUST NOT affect evaluation or type identity.

Constant expressions MAY reference other constants. Validation MUST reject dependency cycles, references to runtime inputs, context or outputs, and expressions that cannot be evaluated at compile time. Integer constants MAY specify collection capacities and other compile-time dimensions.

A typed constant MUST satisfy its declared type under [Conversions](numbers.md#conversions). An untyped numeric constant retains its exact mathematical value until a type is required. For range analysis, an untyped integer constant contributes the singleton range of its value, just as an integer literal does. Compile-time evaluation MUST respect the operator rules and intermediate range limits in [Integer arithmetic and promotion](numbers.md#integer-arithmetic-and-promotion) through [Floating-point semantics](numbers.md#floating-point-semantics).

For example, with an untyped constant `INCREMENT` equal to 1 and a `uint8` variable `counter`, the expression `counter + INCREMENT` has range 1 through 256 and type `uint16`.

## Type aliases and distinct named types

A named type declaration specifies a name, a `kind` and an underlying `type`. Validation MUST reject direct and indirect cycles in type definitions.

| Kind | Identity and conversion |
|---|---|
| `alias` | The name denotes the underlying type and inherits its operations and conversion rules. No conversion is required between the two names. |
| `distinct` | The declaration creates a new type identity. Conversion to or from its underlying type MUST be explicit. |

An alias of a distinct type retains that type’s identity. Two distinct declarations remain incompatible for implicit assignment even when their representations match. Explicit conversions MUST enforce destination range and value constraints under [Conversions](numbers.md#conversions).

Both forms use the storage representation of the underlying type. Type identity requires no runtime tag.

For example, an alias `Counter` of `uint32` is interchangeable with `uint32`. Distinct types `Temperature` and `Voltage` based on `int16` cannot be assigned to one another implicitly.

## Declarative value constraints

A `constraints` mapping restricts the values permitted by the underlying type. All declared and inherited constraints apply together. Constraint parameters MAY reference compile-time constants ([Literals and constants](types.md#literals-and-constants)). Aliases inherit the constraints of their underlying type.

| Constraint | Requirement |
|---|---|
| `min`, `max` | The numeric value is at least the minimum and at most the maximum, respectively. |
| `exclusive_min`, `exclusive_max` | The numeric value is strictly above the minimum and strictly below the maximum, respectively. |
| `allowed` | The value belongs to the specified set. |
| `excluded` | The value does not belong to the specified set. |
| `multiple_of` | The integer value is divisible by the specified positive integer. |
| `min_length`, `max_length` | The collection’s current length lies within the specified inclusive bounds. |

Validation MUST reject constraints incompatible with the underlying type and combinations that admit no value. Constraints cannot extend a type’s representable range or a collection’s capacity. Workspace policies MUST NOT disable constraint enforcement.

Every initialization, assignment and explicit conversion MUST satisfy the destination constraints. Validation MUST reject statically provable violations. A violation during execution MUST trigger macrostep rollback under [Commit and failure](execution.md#commit-and-failure).

For example, a `uint16` with `min: 16`, `max: 4096` and `multiple_of: 16` accepts 16 and 4096. It rejects 24 even though 24 lies within the inclusive bounds.
