# Expressions and pure functions

[Specification index](README.md) · Phase 1 draft

Resolve names, apply precedence and evaluate built-ins and declared functions.

## Language and evaluation

SMAL defines a single expression language for guards, assignment values and constant expressions. Its syntax uses familiar Python conventions, including `and`, `or`, `not` and parentheses. SMAL defines the meaning of each construct independently of the host language. For example, `7 / 3` evaluates to the integer `2` under [Division and remainder](numbers.md#division-and-remainder).

Expressions MUST be deterministic and free of side effects. Evaluating an expression MUST NOT mutate machine state, emit effects, perform I/O or execute arbitrary host-language code. In an assignment, the action applies the write after the expression produces its value.

Implementations MUST resolve names, check types and apply the range rules in [Type system](types.md) before execution. They MUST reject unsupported syntax. A backend MUST preserve the expression’s SMAL meaning, including intermediate types and error behavior.

A [duration literal](types.md#duration-literals) is a single expression token. For example, `context.elapsed >= 5s` compares two durations when `elapsed` has type `duration`.

## Operators and precedence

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

Validation MUST enforce the following restrictions in addition to the type rules in [Type system](types.md).

- [Time arithmetic](types.md#duration-and-timestamp-arithmetic) has distinct operand and result types.
- Arithmetic and numeric comparisons with a floating-point operand follow [mixed floating-point promotion](numbers.md#mixed-floating-point-promotion).
- [String comparisons](types.md#string-comparisons) use case-sensitive ASCII ordering.
- Comparisons and membership tests MUST NOT be chained. Write `a < b and b < c` instead of `a < b < c`.
- A bitwise expression used as a comparison operand MUST be parenthesized. For example, `(flags & mask) == mask` is valid for compatible flags, while `flags & mask == mask` is invalid.
- Logical operands and conditional tests MUST have type `bool`. Numeric values have no implicit truth value. Shifts accept an integer or [byte](types.md#bytes) on the left and require an integer count. Apply the [fixed-width shift rules](numbers.md#bitwise-shifts).
- Expressions MUST NOT contain assignments, compound assignments, increment or decrement operators, pointer arithmetic or exponentiation. User-defined operator overloading is prohibited.

## Evaluation order and short-circuiting

Evaluate operands from left to right unless the rules below specify otherwise. Arithmetic and bitwise operators evaluate both operands on successful execution. Logical operators always return `bool`.

| Expression | Required evaluation |
|---|---|
| `a and b` | Evaluate `a`. If false, return false without evaluating `b`. Otherwise return the value of `b`. |
| `a or b` | Evaluate `a`. If true, return true without evaluating `b`. Otherwise return the value of `b`. |
| `not a` | Evaluate `a` once and return its Boolean complement. |
| `a if condition else b` | Evaluate `condition` first. Evaluate only `a` when true or only `b` when false. |

Evaluate a transition’s guard references in declaration order. Stop at the first false result after applying any negation. This rule applies within one transition. Finding an enabled transition MUST NOT suppress evaluation of competing ordinary candidates under [Transition selection](transitions.md#transition-selection).

Validation MUST check all operands and branches, including those that runtime evaluation skips. For example, `false and (10 / 0 > 1)` fails validation under [Division and remainder](numbers.md#division-and-remainder). For a runtime `uint8` input `inputs.d` equal to zero, `inputs.d != 0 and (10 / inputs.d > 1)` returns false without division. Backends MUST preserve this behavior under optimization. Skipped expressions MUST NOT cause runtime errors.

## Collection indexing

Array, vector and [string](types.md#string-indexing) indices MAY be any expression of integer type. This applies to reads, indexed assignments and the `index` field of the vector operation `remove_at`. Reject Boolean and floating-point indices. Evaluate each index exactly once per access, using the current working values.

Resolve nested accesses from left to right. For `context.matrix[context.row][context.column]`, check the row index against the matrix length before evaluating the column index. Check the column against the selected row’s length. At each level require `0 <= index < len(collection)`. Reject statically provable violations during validation. A runtime violation [rolls back the macrostep](execution.md#commit-and-failure).

## Conditional result types

For `a if condition else b`, require a Boolean condition and validate both branches, even when the condition is constant. Infer one result type before execution, independently of the assignment destination. Evaluate only the selected branch and convert its value to the inferred type.

- Matching types retain their identity. Resolve aliases before comparing types.
- A numeric literal may take the other branch’s numeric type when exactly representable.
- For differing fundamental integer types, choose the narrowest integer type covering the full ranges of both branches. Apply the [integer promotion](numbers.md#integer-arithmetic-and-promotion) tie rule. For example, `int8` and `uint8` together require the range −128 through 255, so the result is `int16`.
- For fundamental numeric branches involving floating point, apply [lossless floating-point promotion](numbers.md#mixed-floating-point-promotion).
- Booleans, enumerations, structures and distinct named types require matching type identities. Sharing an underlying representation does not establish compatibility.

If no lossless common type exists, reject the expression. Authors may use explicit conversions where supported to make the branches compatible.

## Name resolution and namespaces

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

When the expected enumeration type is known, restrict candidate enumeration members to that type ([Enumerations](types.md#enumerations)). This does not give an enum member precedence over a same-named variable. For example, a reference to `inputs.temperature` requires the prefix even if no other declaration uses `temperature`.

After resolving the base name, resolve each field or index against the preceding value’s declared type, as in `context.drive.motors[0].speed`. Expressions MUST NOT access arbitrary host-language attributes. Qualification does not grant additional access rights.

## Minimal built-in library

The initial execution profile supports the following built-ins.

| Category | Operations | Reference |
|---|---|---|
| Guard query | `is_active(states.<path>)` returns `bool` | [Guard access](transitions.md#guard-access) |
| Integer arithmetic | `floor_div`, `ceil_div`, `mod` | [Division and remainder](numbers.md#division-and-remainder) |
| Conversion | `cast(T, value)`, `wrap(T, value)`, `saturate(T, value)` | [Explicit conversion syntax](numbers.md#explicit-conversion-syntax) |
| Time | `now()` returns the current logical timestamp | [Reading logical time](clock.md#reading-logical-time) |
| Time | `timestamp(n)` constructs an absolute timestamp from integer ticks | [Timestamp initialization](types.md#timestamp-initialization) |
| Rounding | `round(x)`, `floor(x)`, `ceil(x)` preserve the floating-point type of `x` | [Floating-point to integer conversion](numbers.md#floating-point-to-integer-conversion) |
| Strings | `concat(a, b, ...)` joins two or more strings | [String concatenation](types.md#string-concatenation) |
| Strings | `substr(s, start, count)` extracts a bounded range | [Substring extraction](types.md#substring-extraction) |
| Collections | `len` and `capacity` for arrays, vectors and strings, `fill` in array initializers | [Arrays and bounded vectors](types.md#arrays-and-bounded-vectors), [strings](types.md#string-indexing) |

Built-ins MUST be side-effect-free, deterministic for the same arguments and machine snapshot, and statically typed. They MUST use bounded storage and MUST NOT access hardware or mutate machine state. A backend MAY evaluate a call at compile time if it preserves the result, evaluation order and error behavior. Unsupported calls MUST produce a compilation diagnostic.

In a guard, `is_active` returns true exactly when the named state belongs to the pre-selection configuration. An active descendant implies that its enclosing composites are active. Pure functions cannot query the configuration directly. A guard may pass the Boolean result as an argument.

Guards and action expressions MAY call `now()`. Reject calls in constant expressions, declaration defaults and user-defined function bodies. A caller may pass `now()` as an explicit timestamp argument to a pure function.

## Function evaluation

A user-defined function MUST declare a unique name, explicitly typed parameters, a return type and exactly one expression. Parameters are immutable and local to the function. Function overloading, external bindings and direct or indirect recursion are prohibited.

Functions MUST be pure and deterministic. An expression MAY reference parameters, literals, enumeration members and compile-time constants, and call built-ins or other user-defined functions. Any runtime data, including inputs, context and outputs, MUST be supplied through explicit arguments. Qualifying a name does not grant access to machine state.

Validation MUST check argument count, argument types and the result type against the declared signature. Argument binding and return values follow the conversion and constraint rules of [Type system](types.md). Calls follow the evaluation rules of [Evaluation order and short-circuiting](expressions.md#evaluation-order-and-short-circuiting). An execution error propagates to the calling macrostep under [Commit and failure](execution.md#commit-and-failure).

A backend MAY inline functions or evaluate calls with compile-time arguments during compilation if it preserves evaluation order, results and error behavior.

## Function declarations

The optional top-level `functions` sequence declares reusable computations. Each function MUST declare a unique `name`, an ordered `parameters` sequence, a `returns` type and a single expression string in `expr`. A function MAY include a `description`. Each parameter requires a `name` unique within the function and an explicit `type`. Use `parameters: []` for a function with no arguments.

```yaml
functions:
  - name: is_within_range
    description: Checks whether a reading falls within inclusive bounds.
    parameters:
      - name: reading
        type: int32
      - name: minimum
        type: int32
      - name: maximum
        type: int32
    returns: bool
    expr: reading >= minimum and reading <= maximum
```

Calls bind arguments in declaration order. For example, `is_within_range(5, 0, 10)` returns true. Parameters are immutable and local. Callers MUST pass runtime data explicitly. A function MAY use literals, constants, enum members and calls to built-ins or other pure functions. Validation MUST reject overloading, external bindings, direct or indirect recursion and incompatible signatures or results. See [user-defined functions](expressions.md#function-evaluation).
