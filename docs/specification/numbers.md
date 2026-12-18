# Conversions and arithmetic

[Specification index](README.md) · Phase 1 draft

Determine integer promotion, division, overflow and floating-point behavior.

## Conversions

An implicit conversion between fundamental numeric types is permitted only when the destination can represent every value of the source type exactly. This test uses the source type’s full range, regardless of the current value. A numeric literal MAY take its destination type directly when its value is exactly representable.

Boolean values MUST NOT implicitly convert to or from numbers. Derived types and enumerations MUST NOT implicitly convert to or from their underlying representations. Sharing a representation does not permit implicit conversion between distinct semantic types.

Other supported numeric conversions MUST be explicit and checked. Validation MUST reject implicit conversions that violate these rules and explicit conversions known to be invalid. When validity depends on runtime data, the runtime MUST check the value before writing the destination. Failure triggers macrostep rollback under [Commit and failure](execution.md#commit-and-failure).

| Source | Destination | Assignment |
|---|---|---|
| `uint8` | `int16` | Implicit. All values fit. |
| `int8` | `uint16` | Explicit. Negative values fail. |
| `uint16` | `float32` | Implicit. All values are exact. |
| `uint32` | `float32` | Explicit. Some values lose precision. |
| Literal `42` | `uint8` | Accepted directly. |
| Literal `300` | `uint8` | Rejected during validation. |

## Explicit conversion syntax

Each conversion takes exactly two arguments. The first must resolve to a destination type at compile time. Reject unknown types and runtime values in this position. The second is an expression evaluated under its own type and range rules before conversion.

| Expression | Behavior |
|---|---|
| `cast(T, value)` | Perform a checked conversion to `T` for a supported source and destination pair. |
| `wrap(T, value)` | Wrap an integer into the destination integer type’s range. |
| `saturate(T, value)` | Clamp an integer to the destination integer type’s minimum or maximum when out of range. |

The result must satisfy the [destination constraints](types.md#declarative-value-constraints). Wrapping and saturation use the integer representation bounds. Neither bypasses narrower declared constraints or changes the evaluation of intermediate expressions.

For example, given a `uint8` counter, addition produces a `uint16` intermediate. The following action explicitly wraps 256 to zero.

```yaml
operations:
  - set: context.counter
    expr: wrap(uint8, context.counter + 1)
```

## Conversion to floating-point types

For integer-to-floating-point casts and `float64` to `float32` casts, round directly from the source value to the nearest representable destination value. At a tie, choose the value with an even least significant significand bit. Compile-time and runtime casts MUST produce identical results. Avoid intermediate rounding through another format.

For example, `cast(float32, 16777217)` yields 16777216.0. Assigning the same literal directly to a `float32` fails the [implicit exactness requirement](#conversions).

Preserve signed zero and representable subnormal results. If rounding produces zero, retain the source sign. Overflow and nonfinite results are errors under the [floating-point rules](#floating-point-semantics).

## Floating-point to integer conversion

For a floating-point operand and an integer destination, `cast(T, x)` truncates toward zero. To choose another rounding rule, apply a rounding function before the cast, as in `cast(int32, round(inputs.speed))`.

| Function | Rule |
|---|---|
| `round(x)` | Nearest integer, choosing the even integer at a tie |
| `floor(x)` | Greatest integer less than or equal to x |
| `ceil(x)` | Least integer greater than or equal to x |

Each rounding function accepts one floating-point operand and returns an integral value in the same type. A `float32` argument produces `float32`, and a `float64` argument produces `float64`. Validation MUST reject integer arguments. A zero result retains the sign of the operand, including negative zero. Conversion to an integer type requires an explicit `cast`.

Check the destination range and constraints **after** truncation or rounding. For example, a floating-point value of 255.75 converts to 255 with `cast(uint8, x)`. Using `cast(uint8, ceil(x))` instead produces 256 before the range check and fails. Reject statically provable failures during validation. Otherwise a failed conversion rolls back the macrostep. Neither `wrap` nor `saturate` accepts floating-point operands.

## Integer arithmetic and promotion

For integer addition, subtraction and multiplication, the result type MUST be inferred independently of the assignment destination. Apply these rules to each operation in an expression. Integer literals contribute their exact values.

For each typed integer operand, range analysis MUST use the least and greatest values permitted by its representation and all mandatory declared and inherited constraints ([Declarative value constraints](types.md#declarative-value-constraints)). An unconstrained operand contributes its full type range. A current runtime value alone cannot narrow these bounds.

These bounds determine arithmetic promotion only. They do not authorize operations on otherwise incompatible types, change implicit conversion rules ([Conversions](numbers.md#conversions)) or waive destination constraints.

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

Assignment follows [Conversions](numbers.md#conversions). For a `uint8` counter, `context.counter + 1` produces a `uint16`. Storing the result back into the counter requires an explicit checked conversion, even when the current value is small.

## Integer overflow and underflow

Integer arithmetic and conversions are checked by default. A checked result outside its required type’s range MUST fail validation if the violation is statically provable. Otherwise, an out-of-range result at runtime MUST fail the macrostep and trigger rollback under [Commit and failure](execution.md#commit-and-failure).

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

## Bitwise shifts

The left operand MUST be an integer or a [byte](types.md#bytes). The shift count MUST be an integer. A byte follows the unsigned eight-bit shift rules and retains its byte type. For a left operand of width `w` bits, the shift count `n` MUST satisfy `0 <= n < w`. Reject statically provable violations during validation. Otherwise check the count before shifting. An invalid runtime count fails the macrostep under [commit and failure](execution.md#commit-and-failure).

The result retains the left operand’s type and width. Shifts do not apply arithmetic promotion. A zero count leaves the value unchanged.

| Operation | Bit behavior |
|---|---|
| `x << n` | Discard the highest `n` bits and fill the low bits with zeros. Interpret a signed result in two’s complement. |
| Unsigned `x >> n` | Discard the lowest `n` bits and fill the high bits with zeros. |
| Signed `x >> n` | Discard the lowest `n` bits and replicate the original sign bit into the high bits. |

Discarded bits never cause arithmetic overflow. Neither wrapping nor saturation permits an invalid count. Backends MUST preserve these results without relying on undefined or implementation-dependent host behavior.

## Division and remainder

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

Apply [Integer arithmetic and promotion](numbers.md#integer-arithmetic-and-promotion) to the mathematical result range of each integer operation over nonzero divisors. For example, dividing an unconstrained `int64` by `-1` MUST fail validation. The possible results include both negative values and `2^63`, which no single supported integer type can represent together.

The `/` operator performs floating-point division only when at least one operand is floating-point and the operands are compatible under [mixed floating-point promotion](#mixed-floating-point-promotion). The assignment destination does not change the operation.

For every operation in this section, a statically provable zero divisor MUST fail validation. A zero divisor encountered during execution MUST fail the macrostep and trigger rollback under [Commit and failure](execution.md#commit-and-failure).

## Mixed floating-point promotion

For arithmetic and numeric comparisons involving at least one floating-point operand, choose the narrowest common type from `float32` and `float64` that preserves both operands exactly. Never narrow a floating-point operand. Use the full range of each typed operand under [implicit conversion rules](#conversions). Runtime values, narrower declared constraints and the assignment destination do not influence this choice.

Promote both operands before evaluating the operation. Arithmetic produces the common type. Comparisons produce `bool`. If no lossless common type exists, reject the expression during validation. The author must use an [explicit conversion](#explicit-conversion-syntax) to select where precision loss is acceptable.

For example, combining `float32` with `uint32` requires `float64` even when the current integer value is zero. Combining `float64` with `uint64` requires an explicit conversion. Integer-only arithmetic continues to use [integer promotion](#integer-arithmetic-and-promotion).

## Floating-point semantics

SMAL permits only finite IEEE 754 binary32 (`float32`) and binary64 (`float64`) values. NaNs and positive or negative infinity are invalid in literals, inputs, stored values and intermediate results.

Each arithmetic operation MUST round its result to the expression’s format using round to nearest, ties to even, before the next operation uses it. Backends MUST preserve subnormal values and signed zero. They MUST NOT silently flush subnormals to zero, retain excess intermediate precision or fuse separate operations. A backend unable to honor these rules MUST reject compilation.

Equality compares numerical values exactly, without a tolerance. Positive and negative zero compare equal even though their signs are preserved. Division by either zero follows [Division and remainder](numbers.md#division-and-remainder). Overflow and nonfinite values MUST fail validation when statically provable and otherwise trigger macrostep rollback under [Commit and failure](execution.md#commit-and-failure). The wrapping and saturation rules in [Integer overflow and underflow](numbers.md#integer-overflow-and-underflow) apply only to integers.

These arithmetic rules do not relax the exactness requirements for implicit conversions and literals in [Conversions](numbers.md#conversions).
