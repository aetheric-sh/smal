<h1 align="center">
  <img src="https://raw.githubusercontent.com/jbaileydev/smal/master/docs/assets/smal_logo.svg" width="300">
</h1><br>

[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/smal-lang)](https://pypi.org/project/smal-lang/)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/smal-lang)](https://pypi.org/project/smal-lang/)
[![License](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)
<!-- [![CI Status](https://github.com/aetheric-sh/smal/actions/workflows/ci.yml/badge.svg)](https://github.com/aetheric-sh/smal/actions) -->
[![Code Styling](https://img.shields.io/badge/style-ruff-purple?logo=ruff&logoColor=white)](https://github.com/aetheric-sh/smal)
[![Code Linting](https://img.shields.io/badge/linting-ruff-purple?logo=ruff&logoColor=white)](https://github.com/aetheric-sh/smal)
[![Release Version](https://img.shields.io/github/v/release/aetheric-sh/smal)](https://github.com/aetheric-sh/smal/releases)
[![Dependabot](https://img.shields.io/badge/dependabot-active-brightgreen?logo=dependabot)](https://github.com/aetheric-sh/smal/security/dependabot)
[![DSL YAML](https://img.shields.io/badge/DSL-YAML-blue)](https://github.com/aetheric-sh/smal)

**SMAL (State Machine Abstraction Language)** is a YAML-based external Domain Specific Language (DSL) for defining extended finite state machines (EFSMs).

See the [implementation roadmap](docs/roadmap.md) for release scope and milestones.

## Example

The [turnstile](examples/turnstile/turnstile.smal) starts locked. A coin unlocks it and emits two actions in order. Pushing while locked leaves the machine unchanged.

```yaml
machine: Turnstile
initial: Locked
events: [coin, push]
actions:
  unlock: {}
  beep: {}
  lock: {}
states:
  Locked:
    transitions:
      - on: coin
        target: Unlocked
        actions:
          - call: unlock
          - call: beep
  Unlocked:
    transitions:
      - on: push
        target: Locked
        actions:
          - call: lock
```

See the [expected trace](examples/turnstile/trace.yaml), [draft language specification](docs/language.md) and [execution semantics](docs/semantics.md).

## Specification

- Declarative, YAML-based text DSL for defining extended finite state machines
- Prioritizes simplicity and readability while supporting the feature set below
- Parsable to an Abstract-Syntax-Tree (AST) for code generation and internal validation
- All DSL constructs represented in-memory by pydantic models for automatic validation

### Features

- Event-driven transitions
- [Optional final states](docs/language.md#optional-final-states) for machines with explicit completion outcomes
- Deferrable events
- [Inline and reusable named guards](docs/language.md#named-and-inline-guards) with an optional [`else` fallback](docs/language.md#fallback-guards) per state and event
- [Declared host actions](docs/language.md#action-declarations) with bounded, typed parameters
- [Typed compile-time constants](docs/language.md#constants)
- Bounded context variables with [fixed-width or inferred integer storage](docs/language.md#integer-bounds)
- Timeouts / Timers
- Simulation
- Hierarchical state machines *(roadmap)*
- Asynchronous / parallel states *(roadmap)*
- Cross-machine communication / cooperation *(roadmap)*

### Design Invariants

- **Run-to-completion semantics**: On successful completion, dispatch drains pending events in FIFO order before returning. Deferred events wait until eligible for replay.
- **Dispatch result**: A completed dispatch reports whether the original input was consumed. Follow-up events do not overwrite that result.
- **Bounded context only**: All context variables must have a finite, declared domain. Unbounded types are rejected at parse time.
- **Bounded queues**: The DSL declares fixed capacities for pending and deferred events. Queue overflow is a runtime error distinct from refusal.
- **Dispatch termination**: A bounded queue can still loop forever if each event raises its successor. Verification checks for repeated complete internal configurations during deterministic dispatch. The runtime must also guard against nontermination and report a distinct error.

### Updates, raises, and actions

Only DSL **updates** modify machine context. **Raises** enqueue internal events. **Actions** expose ordered effects to the host, including their arguments. Host callbacks cannot mutate machine state or reenter dispatch. Feedback enters through explicit inputs or modeled, bounded results. This lets the interpreter and generated code compare effect traces without performing real I/O.

## Codegen

Generate an allocation-free C11 machine with caller-owned storage. Dispatch defaults to `table`, with one read-only record per transition.

```sh
uv run smal generate examples/counter/counter.smal --output build/generated
cc -std=c11 -Wall -Wextra -Werror -pedantic -c build/generated/counter.c -o build/generated/counter.o
```

The `generate`, `verify` and `report` commands accept the same dispatch options. All three strategies use the same public C header.

| Strategy | Representation | Lookup |
| --- | --- | --- |
| `table` (default) | One record per transition with source, event, guard, target, update and effects | Scan records in order until a guard matches |
| `matrix` | One function pointer slot per state/event pair, including empty slots | Index by state and event, then evaluate that pair's guards |
| `switch` | Generated state and event switches | Select a handler and evaluate its guarded blocks |

**Migration.** The previous `--dispatch table` implementation is now `--dispatch matrix`. Use `--dispatch switch` to retain the previous default. Existing output directories may require regeneration with `--force`. Use separate directories to compare implementations.

```sh
uv run smal generate examples/counter/counter.smal -o build/table
uv run smal generate examples/counter/counter.smal --dispatch matrix -o build/matrix
uv run smal generate examples/counter/counter.smal --dispatch switch -o build/switch
uv run smal verify examples/counter/counter.smal
uv run smal report examples/counter/counter.smal --dispatch matrix --format json -o build/matrix/report.json
```

With table dispatch, a transition's `actions` list becomes a [read-only array of effect callbacks embedded in its table row](src/smal/codegen/README.md#dispatch-strategies). Each callback stages one effect in the declared order. The host receives the full list only after all updates and arguments pass their range checks.

Each verification run checks the selected strategy against the interpreter.

The command validates the machine, creates the output directory and prints the paths to `counter.h` and `counter.c`. The machine name determines the filenames. Pass `--prefix device` to use C symbols such as `device_init` and `device_dispatch` while keeping the filenames.

Use `-o DIR` or `--output DIR` to select the required destination. Identical files are left untouched. If either file differs, generation stops before writing either file. Use `--force` to replace differing regular files. Output symlinks and the input machine are protected even with `--force`.

Exit status is 0 on success, 1 for validation or C type errors and 2 for invalid arguments, output conflicts or file access errors. Diagnostics go to stderr.

See the [code generation guide](src/smal/codegen/README.md) for the in-memory Python API and packaged Jinja2 templates. Python callers can [compose custom templates from C macros](src/smal/codegen/README.md#composing-c-templates). CLI template selection, optional debug hooks, C++ and Rust are planned extensions.

## Testing

> Successful exhaustive verification establishes observational equivalence between the reference semantics and the tested generated implementation for all reachable configurations and modeled input sequences, subject to the declared execution assumptions.

### State-space estimate

Before exhaustive exploration, report an upper bound on the number of reference configurations. Multiply the state count by the sizes of all context domains, queue domains, timer domains, and any other persistent control domains. Count each component once.

For an ordered queue of capacity `k` with `E` distinct possible entries (including payloads), the domain size is `sum(E^i for i = 0..k)`, including the empty queue. For example, two states, a counter in 0–3, and a queue of capacity two with two event types give at most `2 × 4 × (1 + 2 + 4) = 56` configurations.

Report the product-machine bound separately as the product of the reference and target bounds. Reachability can reduce both counts considerably. These estimates do not include intermediate steps within a dispatch.

### Pipeline

| Step | What | Catches |
| ------ | ------ | --------- |
| 1. Pre-checks | Validate the AST and resolve references | Malformed specifications |
| 2. State-space estimate | Report theoretical bounds before exploration | Potential resource limits |
| 3. Property checks | Explore reachable configurations and check dispatch termination | Invariant violations, unreachable states, deadlocks, internal cycles |
| 4. Generate and compile | Emit C and build with strict flags such as `-Wall -Wextra -Werror -Wconversion -Wsign-compare -pedantic` | Compile errors and unsafe conversions |
| 5. BFS equivalence | Explore reachable pairs of configurations under every modeled input | Differences in results, state, context, ordered effects, queues, timers, or errors |
| 6. Sanitizers | Repeat equivalence checks with ASan and UBSan | Detectable memory and arithmetic errors |
| 7. Determinism diff | Generate twice and compare artifacts byte for byte | Non-deterministic output |

Report **PASS** only after exhaustive completion, **FAIL** for a detected violation, and **INCONCLUSIVE** when resource limits prevent completion. Include a shortest replayable input trace for behavioral counterexamples.

Initial property checks cover reachability, invariants, deadlock freedom, and dispatch termination. General liveness properties require analysis of infinite executions and explicit fairness assumptions. They are deferred to the [roadmap](docs/roadmap.md#future-work).

### Test strategy

- **Unit tests** cover parsing, expressions, validation rules, and runtime operations.
- **Golden tests** compare diagnostics, hand-authored execution traces, and generated files against reviewed fixtures.
- **Property-based tests** use Hypothesis to generate small bounded machines and edge cases.
- **Differential tests** run the independent reference interpreter and compiled target on the same inputs. Deliberately faulty targets test whether the checker detects mismatches.

### Pre-checks (Step 1 Detail)

| Check | Severity |
| ------- | ---------- |
| Exactly one initial state with ≥ 1 outgoing transition | Error |
| All states structurally reachable from initial state | Error |
| Every nonfinal state has outgoing transitions and every declared final state has none | Error |
| No ambiguous transitions (deterministic dispatch) | Error |
| No redundant / equivalent states | Warning |
| State names are unique | Error |
| All transition targets are declared states | Error |
| All transition events are declared events | Error |
| Constants resolve without cycles and fit their declared types | Error |
| Integer bounds fit the requested representation | Error |
| Context types are all bounded | Error |
| Initial context values are in bounds | Error |
| Every transition's context update produces a value within bounds | Error (if statically checkable) / Warning |
| No undefined context reads | Error |
| Context variable names are unique | Error |
| No duplicate transition definitions | Error |
| State, event, and context variable names don't collide | Error |
| All named guards resolve to Boolean expressions without direct or indirect cycles | Error |

Pre-checks report source locations. Structural checks inspect the transition graph. Exploration then accounts for guards and updates to determine actual reachability and whether any reachable nonfinal configuration refuses every input.

### Timers & Deferrable Events in the Equivalence Check

Model timer expirations as additional inputs. Include timer activation state and bounded queue contents in each configuration. Check expiration eligibility and deferred-event replay in both implementations. This covers modeled event sequences, without proving wall-clock timing or eventual delivery.

### What this does *not* cover

- Correctness of the reference interpreter, host callbacks, or physical I/O
- Absence of every form of undefined behavior, even after sanitizer runs
- Proof that the **codegen function itself** is correct for all possible inputs (would require formally verifying the generator)
- Equivalence under **unbounded** context (rejected at parse time by design)
- Bugs-by-omission (edge cases absent from the spec — no tool can catch these)

## Command-line interface

Run `uv run smal` for the command list or add `-h` or `--help` to any command. Use `uv run smal --version` to print the installed version.

| Command | Purpose |
| --- | --- |
| [`validate FILE`](#validating-a-machine) | Check structure, expressions and semantics |
| [`simulate FILE EVENT...`](#simulating-a-machine) | Emit one JSON object for each input |
| [`analyze FILE`](#exploring-a-machine) | Estimate state-space and dispatch bounds |
| [`check FILE`](#exploring-a-machine) | Explore reachable configurations and check properties |
| [`diagram FILE`](#mermaid-diagrams) | Render a Mermaid state diagram |
| [`generate FILE -o DIR`](#codegen) | Write a C11 header and source file |
| [`verify FILE`](#verifying-generated-c) | Compare the interpreter against both compiled C builds |
| [`report FILE`](#validation-reports) | Run the pipeline and report every check as text or JSON |

The Typer CLI uses Rich for interactive help, diagnostics, progress and summary tables. Redirecting a stream keeps that stream plain. Progress appears only when both stdout and stderr are interactive. Set `NO_COLOR=1` to disable styling, tables and progress. CI sessions also use plain output. Diagnostics go to stderr. Simulation always writes JSON Lines to stdout, including in a terminal.

```sh
uv run smal check --help
NO_COLOR=1 uv run smal check examples/counter/counter.smal
uv run smal simulate examples/counter/counter.smal increment reset > trace.jsonl
```

| Exit code | Meaning |
| --- | --- |
| 0 | Success, including help, version and completed simulations with refused events |
| 1 | Machine validation, simulation, generation or verification failure, including a failed property check |
| 2 | Usage error, unknown simulation event, unreadable input or output file conflict or access error |
| 3 | Inconclusive check or verification, including exhausted exploration limits or an unavailable verification toolchain |

## Validating a machine

```sh
uv run smal validate examples/counter/counter.smal
```

The command checks YAML, machine structure, expression syntax and semantics. It resolves declarations, checks types and ranges, validates structural reachability and rejects overlapping guards. An overlap diagnostic includes a context valuation that enables both transitions. Use `smal check` to explore reachable runtime configurations.

| Exit status | Meaning |
| --- | --- |
| 0 | Validation succeeded. The command prints a summary to stdout. |
| 1 | Validation failed or determinism could not be established. Diagnostics go to stderr. |
| 2 | Invalid command arguments or a file access error. |

The decoder stops at the first YAML error. Structural validation runs after decoding, and expression parsing runs after structural validation succeeds. For a missing field, the diagnostic points to its containing mapping. Semantic analysis stops at the first error to avoid reporting dependent failures.

Each guard pair and each integer range check has a default budget of 10,000 [interval checks](docs/semantics.md#static-analysis-limits). Unresolved overlap blocks lowering. An unresolved range produces a warning and requires a runtime check.

Python callers can use `smal.core.validation.validate_file(path)` to get the same diagnostics as a list. An empty list means no issues. Warnings go to stderr and do not change the success status. File access errors raise `OSError`.

## Mermaid diagrams

```sh
uv run smal diagram examples/review/review.smal
uv run smal diagram examples/traffic_light/traffic_light.smal --format mermaid -o build/traffic_light.mmd
```

`smal diagram` validates the machine and writes plain Mermaid source to stdout. Use `-o FILE` or `--output FILE` to save it instead. Parent directories are created as needed. Diagnostics go to stderr. Invalid machines leave the destination untouched.

Paste the output into a Mermaid editor or a Markdown code block marked `mermaid`. The [review machine](examples/review/review.smal) renders as follows.

```mermaid
stateDiagram-v2
    %% Review
    state "Pending" as S0
    state "Approved" as S1
    state "Rejected" as S2
    [*] --> S0
    S0 --> S1 : approve / publish()
    S0 --> S2 : reject
    S1 --> [*]
    S2 --> [*]
```

The incoming `[*]` arrow selects the initial state. Each final state has an outgoing arrow to `[*]`. An omitted target becomes a self-transition. Labels show the event, an optional guard in brackets, then any updates and action calls after `/`. Updates happen simultaneously, followed by actions in declaration order on the transition. Guard names, constants and `else` retain their original spelling.

Python callers can render the validated declarations without reading the file twice.

```python
from smal.core.validation import analyze_source
from smal.diagramming import render_mermaid

machine, diagnostics = analyze_source("examples/review/review.smal")
if machine is not None:
    print(render_mermaid(machine.source), end="")
```

## Validation reports

Use `smal report` to run the [verification pipeline](#pipeline) and see what each check examined. Use `smal validate` for a quick static check. A complete report needs the same [C compiler and sanitizer support](#verifying-generated-c) as `smal verify`.

```sh
uv run smal report examples/counter/counter.smal
uv run smal report examples/counter/counter.smal --format json
uv run smal report examples/counter/counter.smal -o build/counter.txt
uv run smal report examples/counter/counter.smal --format json -o build/counter.json
```

The default is text on stdout. `--output FILE` or `-o FILE` creates missing parent directories and replaces the selected report file. It leaves stdout empty. The input machine and output symlinks are protected. File output and JSON are free of progress indicators and terminal styling. Failed and incomplete runs still produce reports. Argument and file access errors go to stderr with exit code 2.

Each report records the input, SMAL version, C dispatch strategy, reproducible command, effective limits, overall status and a list of checks grouped by stage. The command records analysis options independently of output format and destination. Compiler arguments use filenames relative to the temporary build directory. Checks include available evidence such as source diagnostics, state-space bounds, dispatch counts by event and matched dispatches for each C executable.

| Check outcome | Meaning |
| --- | --- |
| PASS | The check completed successfully. Warnings may still require attention. |
| FAIL | The check found a violation or failed to build the target. |
| INCONCLUSIVE | The check could not establish its result, for example because exploration stopped early. |
| SKIPPED | A prerequisite stopped the check from running or the check did not apply. |

The summary counts outcomes separately from warnings and errors. A failed check without a coded diagnostic counts as one error. Overall PASS, FAIL and INCONCLUSIVE exit with 0, 1 and 3 respectively. A behavioral counterexample includes the input trace and a replay command. An empty trace identifies an initial failure.

Use `--search-limit` to set the interval budget per guard overlap or range check (default 10,000). An unresolved guard overlap stops the report as INCONCLUSIVE. An unresolved range produces a warning and permits runtime verification. The [exploration limits](#exploring-a-machine) and verification timeout also apply.

```sh
# Exercise warnings, a replayable failure and an incomplete search.
uv run smal report examples/counter/counter.smal --search-limit 1
uv run smal report tests/fixtures/exploration/invariant.smal
uv run smal report examples/counter/counter.smal --max-dispatches 1
```

Python callers can use the same structured results.

```python
from pathlib import Path

from smal.report import build_report

report = build_report(Path("examples/counter/counter.smal"), timeout=30)
print(report.status, report.summary)
for check in report.checks:
    print(check.stage, check.name, check.status, check.detail)
```

## Loading a machine in Python

After installing the package, load a file or pass YAML text to the same structural validator.

```python
from smal import Machine
from smal.core.semantics import lower

machine = Machine.from_file("examples/counter/counter.smal")
path = ("states", "Ready", "transitions", 0, "guard")
print(machine.expression(path))  # Parsed comparison
print(machine.span(path))        # Original YAML location
ir = lower(machine)
print(ir.context[0].domain)      # Resolved bounds and requested storage

other = Machine.from_yaml("""
machine: Pulse
initial: Ready
events: [tick]
states:
  Ready:
    transitions:
      - on: tick
""")
```

The YAML decoder checks syntax and duplicate keys and raises `smal.core.loader.LoadError` on failure. Pydantic validates the document structure and raises `pydantic.ValidationError` with field paths. Expression errors include the underlying SMAL diagnostic in each error entry’s `ctx["error"].diagnostic`. Call `lower(machine)` to perform semantic validation and get immutable IR. On failure, `smal.core.semantics.SemanticError` carries a `diagnostic`. On success, inspect `ir.warnings` for unresolved ranges.

Validation parses constant values, named and inline guards, updates and action arguments. Use `machine.expression(path)` to retrieve the immutable tree. Omitted guards and `else` return `None`. Model fields retain the original scalar values for serialization. Trees reflect the input at validation time. After editing data, call `Machine.model_validate(data)` to build a fresh model.

For YAML escapes or folded lines that change offsets, the root span and syntax errors cover the entire scalar. Child locations in these expressions are relative to the decoded text.

Use `machine.span(path, key=True)` for a mapping key. Omitted fields have no source span. Use `Machine.model_json_schema()` to inspect the structural schema.

## Simulating a machine

Start at the initial state and pass one or more declared event names in order.

```sh
uv run smal simulate examples/counter/counter.smal increment increment increment
```

The CLI prints one JSON object per event. The third increment reaches a counter already at its limit.

```jsonl
{"input": "increment", "result": "accepted", "state": "Ready", "context": {"count": 1}, "effects": [["display", 1]]}
{"input": "increment", "result": "accepted", "state": "Ready", "context": {"count": 2}, "effects": [["display", 2]]}
{"input": "increment", "result": "refused", "state": "Ready", "context": {"count": 2}, "effects": []}
```

A refusal is a completed step and the run continues. Unknown event names fail before any output with exit status 2. Validation and runtime range errors exit with status 1. A failed step emits no record and earlier successful records remain available. Effects describe host actions without executing them.

```python
from smal import Machine
from smal.core.interpreter import dispatch, initial_configuration, simulate
from smal.core.semantics import lower

ir = lower(Machine.from_file("examples/turnstile/turnstile.smal"))
start = initial_configuration(ir)
unlocked = dispatch(ir, start, "coin")
locked = dispatch(ir, unlocked.configuration, "push")

for step in simulate(ir, ["push", "coin", "push"]):
    print(step.event, step.result, step.configuration.state, step.effects)
```

Each call to `simulate` starts a fresh run. Use `dispatch` to continue from an immutable configuration. An unknown event raises `ValueError`. A failed bounds check raises `RangeError` and leaves the input configuration unchanged.

## Exploring a machine

```sh
uv run smal analyze tests/fixtures/exploration/counter.smal
uv run smal check tests/fixtures/exploration/counter.smal
```

The [two-state counter](tests/fixtures/exploration/counter.smal) has eight possible state and context combinations. Only four are reachable. Checking both events at each of those four configurations takes eight dispatches. A theoretical bound above the configured limit does not prevent exploration.

`smal analyze` prints the reference bounds without exploring. `smal check` prints the same bounds first, then checks [invariants](docs/language.md#invariants), deadlocks, runtime range errors and state reachability. It reports per-event counts including refusals. For a behavioral violation it prints a replay command or identifies an initial failure. Simulation reproduces the observations. The checker evaluates the properties.

| Result | Exit status | Meaning |
| --- | --- | --- |
| PASS | 0 | All reachable configurations and inputs checked successfully |
| FAIL | 1 | A violation was found. Invalid machines also exit with 1 before exploration. |
| INCONCLUSIVE | 3 | Exploration stopped without a conclusion |

Invalid arguments and file access errors exit with 2. Defaults are `--max-configurations 100000` and `--max-dispatches 1000000`. Optionally supply `--timeout SECONDS` as a positive integer. The exploration deadline is checked between dispatches and excludes validation.

```python
from smal import Machine
from smal.core.exploration import check, estimate
from smal.core.semantics import lower

ir = lower(Machine.from_file("examples/counter/counter.smal"))
print(estimate(ir).configurations)
result = check(ir)
print(result.status, len(result.predecessors), result.dispatches)
```

## Verifying generated C

```sh
uv run smal verify examples/counter/counter.smal
uv run smal verify examples/traffic_light/traffic_light.smal --timeout 30
```

Use a C11 compiler with AddressSanitizer and UndefinedBehaviorSanitizer support. The verifier runs `cc` by default. Set `CC` to a compiler executable such as `gcc`. It generates fresh source in a temporary directory and leaves existing C files untouched.

The verifier runs the reference property checks, compares two independent generations byte for byte, and compiles a strict C11 executable and a second executable with ASan and UBSan. Both must agree with the interpreter on the initial snapshot and every reachable dispatch. The [verification harness](src/smal/codegen/README.md#verification) observes refusals, state, context, ordered effects, arguments and errors. Leak scanning defaults to off for the allocation-free probe because Linux process tracing can prevent it from running. Explicit `ASAN_OPTIONS` take precedence.

The counter has three reachable configurations and three declared inputs. A successful run checks all nine dispatches in each executable. The product bound of nine configuration pairs counts possible combinations of reference and target snapshots. Only three matching pairs are reachable.

| Exit status | Meaning |
| --- | --- |
| 0 | PASS after both exhaustive comparisons finish |
| 1 | Invalid input, property failure, generation or strict compilation failure, behavioral mismatch or sanitizer finding |
| 2 | Invalid arguments or an unreadable input file |
| 3 | INCONCLUSIVE due to a resource limit, unavailable compiler or unsuccessful sanitizer build |

The exploration limits match `smal check`. The optional `--timeout SECONDS` covers reference exploration, generation, compilation and comparison after validation. A behavioral failure includes a shortest input trace and a `smal simulate` command to replay the reference behavior. An initialization mismatch requires no inputs. The comparison assumes all persistent target state is in the caller-owned snapshot.

```python
from smal import Machine
from smal.core.semantics import lower
from smal.verification import verify

result = verify(lower(Machine.from_file("examples/counter/counter.smal")), timeout=30)
print(result.status, result.reason, result.trace)
```

## Local development

Use Python 3.11 or later and uv. The full verification suite also requires a C11 compiler with ASan and UBSan. From the repository root, run the following commands to install the locked dependencies and check the CLI.

```sh
uv sync --locked
uv run smal --help
uv run smal --version
```

To run the same checks as CI, use these commands.

```sh
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest --cov
```

## Tooling

- **Diagramming**: [Mermaid state diagrams](#mermaid-diagrams). SVG and PlantUML are planned.
- **Simulation / test harness**: CLI step-through simulation, programmatic simulation of event sequences, sequential playback (capture a known bug as an event sequence and replay it)
- **CLI-first**: Everything available as one-shot CLI commands — usable as a shell tool and in CI
- **Diff/merge**: Structural diff via `git diff` on the YAML source

## Roadmap

See the [implementation roadmap](docs/roadmap.md) for milestones, release criteria, and future work.
