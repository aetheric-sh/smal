# Command-line interface

Run these examples from the repository root after [installation](../README.md#installation). For library use, see the [Python guide](python.md).

Run `smal` for the command list or add `-h` or `--help` to any command. Use `smal --version` to print the installed version.

| Command | Purpose |
| --- | --- |
| [`validate FILE`](#validating-a-machine) | Check structure, expressions and semantics |
| [`simulate FILE EVENT...`](#simulating-a-machine) | Emit one JSON object for each input |
| [`debug FILE`](../src/smal/debug/README.md) | Step through saved inputs, explain dispatches and save branches |
| [`decode FILE CAPTURE`](../src/smal/debug/FORMAT.md) | Decode a binary capture as JSON |
| [`compare FILE CAPTURE`](../src/smal/debug/README.md#find-the-first-difference) | Locate the first device divergence or report incomplete evidence |
| [`replay FILE TRACE`](#replaying-a-trace) | Compare a saved simulation or rerun a failing input sequence |
| [`analyze FILE`](#exploring-a-machine) | Estimate state-space and dispatch bounds |
| [`check FILE`](#exploring-a-machine) | Explore reachable configurations and check properties |
| [`diagram FILE`](#mermaid-diagrams) | Render a Mermaid state diagram |
| [`generate FILE -o DIR`](#generating-c) | Write the C11 pair or render custom templates |
| [`verify FILE`](#verifying-generated-c) | Compare the interpreter against both compiled C builds |
| [`report FILE`](#validation-reports) | Run the pipeline and report every check as text or JSON |

The Typer CLI uses Rich for interactive help, diagnostics, progress and summary tables. Redirecting a stream keeps that stream plain. Progress appears only when both stdout and stderr are interactive. Set `NO_COLOR=1` to disable styling, tables and progress. CI sessions also use plain output. Diagnostics go to stderr. Simulation always writes JSON Lines to stdout, including in a terminal.

```sh
smal check --help
NO_COLOR=1 smal check examples/counter/counter.smal
smal simulate examples/counter/counter.smal increment reset > trace.jsonl
```

| Exit code | Meaning |
| --- | --- |
| 0 | Success, including help, version and completed simulations with refused events |
| 1 | Machine validation, simulation, generation or verification failure, including a failed property check |
| 2 | Usage error, unknown simulation event, unreadable input or output file conflict or access error |
| 3 | Inconclusive check or verification, including exhausted exploration limits or an unavailable verification toolchain |

## Validating a machine

```sh
smal validate examples/counter/counter.smal
```

The command checks YAML, machine structure, expression syntax and semantics. It resolves declarations, checks types and ranges, validates structural reachability and rejects overlapping guards. An overlap diagnostic includes a context valuation that enables both transitions. Use `smal check` to explore reachable runtime configurations.

| Exit status | Meaning |
| --- | --- |
| 0 | Validation succeeded. The command prints a summary to stdout. |
| 1 | Validation failed or determinism could not be established. Diagnostics go to stderr. |
| 2 | Invalid command arguments or a file access error. |

The decoder stops at the first YAML error. Structural validation runs after decoding, and expression parsing runs after structural validation succeeds. For a missing field, the diagnostic points to its containing mapping. Semantic analysis stops at the first error to avoid reporting dependent failures.

Each guard pair and each integer range check has a default budget of 10,000 [interval checks](semantics.md#static-analysis-limits). Unresolved overlap blocks lowering. An unresolved range produces a warning and requires a runtime check.

## Simulating a machine

Start at the initial state and pass one or more declared event names in order.

```sh
smal simulate examples/counter/counter.smal increment increment increment
```

The CLI prints one JSON object per event. The third increment reaches a counter already at its limit.

```jsonl
{"input": "increment", "result": "accepted", "state": "Ready", "context": {"count": 1}, "effects": [["display", 1]]}
{"input": "increment", "result": "accepted", "state": "Ready", "context": {"count": 2}, "effects": [["display", 2]]}
{"input": "increment", "result": "refused", "state": "Ready", "context": {"count": 2}, "effects": []}
```

A refusal is a completed step and the run continues. Unknown event names fail before any output with exit status 2. Validation and runtime range errors exit with status 1. A failed step emits no record and earlier successful records remain available. Effects describe host actions without executing them.

## Replaying a trace

Use `simulate --save-trace FILE` (or `-o FILE`) to keep a run while printing the same JSON Lines to stdout. Redirected simulator output also works.

```sh
smal simulate examples/counter/counter.smal increment reset -o build/run.jsonl
smal replay examples/counter/counter.smal build/run.jsonl
smal replay examples/counter/counter.smal examples/counter/trace.yaml
```

Replay starts from the initial configuration. Each row supplies the input and the expected result, state, complete context and ordered effects. A `.yaml` or `.yml` trace can contain a list of the same records. Replay checks all rows and event names before running. It prints actual observations as JSON Lines and stops at the first mismatch, reporting the step, event, field and values on stderr.

A matching trace exits with 0. A mismatch or runtime failure exits with 1. An unreadable, malformed or empty trace, or an unknown input, exits with 2.

## Saving a counterexample

Both `check` and `verify` accept `--save-counterexample FILE`. The following example deliberately violates an invariant. Both commands exit with 1.

```sh
smal check tests/fixtures/exploration/invariant.smal --save-counterexample build/failure.json
smal replay tests/fixtures/exploration/invariant.smal build/failure.json
```

The JSON file records the format (`smal-counterexample-v1`), machine name, ordered events and original failure reason. An empty event list means the failure occurred at initialization. A range error includes the input that triggered it.

Replay requires the same machine name. It prints the recorded reason to stderr, runs the inputs through the current Python interpreter and checks the final configuration for invariant violations and deadlock. A runtime or property failure exits with 1. If the path now completes successfully, replay exits with 0. Rerun `smal verify` with the original dispatch strategy to investigate C mismatches. Replay alone neither compiles C nor checks other paths.

Both save options create parent directories and replace regular files atomically. They protect the input machine and output symlinks. A failed simulation leaves an existing trace untouched. A passing or inconclusive search, or a failure without an input path, leaves an existing counterexample untouched.

## Exploring a machine

```sh
smal analyze tests/fixtures/exploration/counter.smal
smal check tests/fixtures/exploration/counter.smal
```

The [two-state counter](../tests/fixtures/exploration/counter.smal) has eight possible state and context combinations. Only four are reachable. Checking both events at each of those four configurations takes eight dispatches. A theoretical bound above the configured limit does not prevent exploration.

`smal analyze` prints the reference bounds without exploring. `smal check` prints the same bounds first, then checks [invariants](language.md#invariants), deadlocks, runtime range errors and state reachability. It reports per-event counts including refusals. For a behavioral violation it prints a replay command or identifies an initial failure. Simulation reproduces the observations. The checker evaluates the properties.

| Result | Exit status | Meaning |
| --- | --- | --- |
| PASS | 0 | All reachable configurations and inputs checked successfully |
| FAIL | 1 | A violation was found. Invalid machines also exit with 1 before exploration. |
| INCONCLUSIVE | 3 | Exploration stopped without a conclusion |

Invalid arguments and file access errors exit with 2. Defaults are `--max-configurations 100000` and `--max-dispatches 1000000`. Optionally supply `--timeout SECONDS` as a positive integer. The exploration deadline is checked between dispatches and excludes validation.

## Mermaid diagrams

```sh
smal diagram examples/review/review.smal
smal diagram examples/traffic_light/traffic_light.smal --format mermaid -o build/traffic_light.mmd
```

`smal diagram` validates the machine and writes plain Mermaid source to stdout. Use `-o FILE` or `--output FILE` to save it instead. Parent directories are created as needed. Diagnostics go to stderr. Invalid machines leave the destination untouched.

Paste the output into a Mermaid editor or a Markdown code block marked `mermaid`. The [review machine](../examples/review/review.smal) renders as follows.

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

## Generating C

Use `--trace transitions`, `--trace context` or `--trace full` with `generate` and `verify` for [device tracing](../src/smal/debug/README.md#capture-firmware-behavior). Tracing defaults to off.

Generate an allocation-free C11 machine with caller-owned storage. Dispatch defaults to `table`, with one read-only record per transition.

```sh
smal generate examples/counter/counter.smal --output build/generated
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
smal generate examples/counter/counter.smal -o build/table
smal generate examples/counter/counter.smal --dispatch matrix -o build/matrix
smal generate examples/counter/counter.smal --dispatch switch -o build/switch
smal verify examples/counter/counter.smal
smal report examples/counter/counter.smal --dispatch matrix --format json -o build/matrix/report.json
```

With table dispatch, a transition's `actions` list becomes a [read-only array of effect callbacks embedded in its table row](../src/smal/codegen/README.md#dispatch-strategies). Each callback stages one effect in the declared order. The host receives the full list only after all updates and arguments pass their range checks.

Each verification run checks the selected strategy against the interpreter.

`smal generate` validates the machine, creates the output directory and prints the paths to `counter.h` and `counter.c`. The machine name determines the filenames. Pass `--prefix device` to use C symbols such as `device_init` and `device_dispatch` while keeping the filenames.

Use `-o DIR` or `--output DIR` to select the required destination. Identical files are left untouched. If either file differs, generation stops before writing either file. Use `--force` to replace differing regular files. Output symlinks and the input machine are protected even with `--force`.

Exit status is 0 on success, 1 for validation or C type errors and 2 for invalid arguments, output conflicts or file access errors. Diagnostics go to stderr.

### Custom templates

Pass `--template FILE` (`-t`) to render a trusted Jinja file. SMAL renders only the templates you select. Repeat the option for multiple files. Each output takes the template basename with the final `.j2` removed. With one template, `--filename NAME` (`-n`) sets the exact output filename, including its extension.

For example, save the following as `events.h.j2` to share just the event enum with a host application.

```jinja
{% import "macros/declarations.j2" as decl %}
{% for enum in model.enums if enum.name == types.event %}
{{ decl.enum(enum) }}
{% endfor %}
```

```sh
smal generate examples/counter/counter.smal -o build/host -t events.h.j2 -n counter_events.h
```

SMAL loads the selected file directly. Jinja imports, includes and parent templates resolve first from SMAL's package, then from the selected file's directory. You can keep helpers next to your templates and use the [built-in macros and template variables](../src/smal/codegen/README.md#composing-c-templates) in the same file. The current model and macro signatures differ from v0.6.6. Update older templates manually.

Keep output separate from template sources. SMAL renders every file before writing. Template syntax errors, missing imports and undefined variables exit with 1. Missing template files, duplicate output names and invalid filenames exit with 2. Even with `--force`, an output cannot replace a selected input template.

**Use only templates you trust.** Jinja runs in the SMAL process without a sandbox. Compile and test custom output separately. `verify` and `report` check the packaged C implementations.

## Verifying generated C

```sh
smal verify examples/counter/counter.smal
smal verify examples/traffic_light/traffic_light.smal --timeout 30
```

Use a C11 compiler with AddressSanitizer and UndefinedBehaviorSanitizer support. The verifier runs `cc` by default. Set `CC` to a compiler executable such as `gcc`. It generates fresh source in a temporary directory and leaves existing C files untouched.

The verifier runs the reference property checks, compares two independent generations byte for byte, and compiles a strict C11 executable and a second executable with ASan and UBSan. Both must agree with the interpreter on the initial snapshot and every reachable dispatch. The [verification harness](../src/smal/codegen/README.md#verification) observes refusals, state, context, ordered effects, arguments and errors. Leak scanning defaults to off for the allocation-free probe because Linux process tracing can prevent it from running. Explicit `ASAN_OPTIONS` take precedence.

The counter has three reachable configurations and three declared inputs. A successful run checks all nine dispatches in each executable. The product bound of nine configuration pairs counts possible combinations of reference and target snapshots. Only three matching pairs are reachable.

| Exit status | Meaning |
| --- | --- |
| 0 | PASS after both exhaustive comparisons finish |
| 1 | Invalid input, property failure, generation or strict compilation failure, behavioral mismatch or sanitizer finding |
| 2 | Invalid arguments or an unreadable input file |
| 3 | INCONCLUSIVE due to a resource limit, unavailable compiler or unsuccessful sanitizer build |

The exploration limits match `smal check`. The optional `--timeout SECONDS` covers reference exploration, generation, compilation and comparison after validation. A behavioral failure includes a shortest input trace and a `smal simulate` command to replay the reference behavior. An initialization mismatch requires no inputs. The comparison assumes all persistent target state is in the caller-owned snapshot.

## Validation reports

Use `smal report` to run the [verification pipeline](#verifying-generated-c) and see what each check examined. Use `smal validate` for a quick static check. A complete report needs the same [C compiler and sanitizer support](#verifying-generated-c) as `smal verify`.

```sh
smal report examples/counter/counter.smal
smal report examples/counter/counter.smal --format json
smal report examples/counter/counter.smal -o build/counter.txt
smal report examples/counter/counter.smal --format json -o build/counter.json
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
smal report examples/counter/counter.smal --search-limit 1
smal report tests/fixtures/exploration/invariant.smal
smal report examples/counter/counter.smal --max-dispatches 1
```
