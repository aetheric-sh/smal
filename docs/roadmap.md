# SMAL implementation roadmap

The first release targets a bounded counter that can be parsed, simulated, compiled to C, and exhaustively verified against an independent Python interpreter. The [README](../README.md) defines the intended language and verification guarantees.

Estimates assume one developer working full time. Each milestone includes tests and documentation. The checkboxes track completion.

| Milestone | Estimate | Deliverable |
| --- | --- | --- |
| M-1 | Complete | Project foundation |
| M0 | 3–5 days | Language and execution semantics |
| M1 | 1 week | Parser, AST, diagnostics |
| M2 | 1–2 weeks | Semantic validation and normalized IR |
| M3 | 1 week | Reference interpreter and simulation |
| M4 | 1 week | State-space estimates and exhaustive exploration |
| M5 | 1–2 weeks | Switch-based C generator |
| M6 | 1–2 weeks | Behavioral equivalence and v0.1.0 |
| M7 | 2–3 weeks | Queues, deferral, timers, and C backend options |
| M8 | Re-estimate | Validation reports, CLI experience, developer tooling and packaging |

## First release

### M-1 — Project foundation

- [x] Package the CLI, core, and code generation modules with setuptools and uv.
- [x] Test the installed `smal` command, including help, version, and invalid options.
- [x] Configure Ruff, pytest, and subprocess coverage for local development and CI.

### M0 — Language and execution semantics

See the [language draft](language.md) and [execution rules and traces](semantics.md).

- [x] Write language and semantics documents with turnstile, counter, and traffic light examples.
- [x] Define [fixed-width integers](language.md#integer-bounds) and [typed constants](language.md#constants) for the first release.
- [x] Specify bounded booleans, integers, enums, guard expressions, arithmetic, overflow, transition selection, update ordering, refusal, and observable actions.
- [x] Define queue overflow, deferral, replay, and a runtime termination policy suitable for fixed-memory C. Distinguish machine errors from verification resource limits.

**Done when** each example has a hand-authored trace with unambiguous results, states, context values, and ordered effects.

### M1 — Parser, AST, and diagnostics

- [x] Define immutable source locations, spans, severity levels and structured diagnostics with stable codes and related locations.
- [x] Load YAML 1.2 with duplicate-key detection and source locations.
- [x] Parse typed constants, fixed-width integers and symbolic bounds and initializers. Test missing bounds on generic `int` variables and parameters.
- [x] Parse optional `guards` mappings and inline transition guards using the same expression grammar.
- [x] Parse top-level action signatures and require a `transitions` list in each state, including final states.
- [x] Build a strict Pydantic AST. Reject unknown fields and unbounded context declarations.
- [x] Define immutable expression nodes with source spans for literals, names, unary operations and binary operations.
- [x] Tokenize decoded expressions with source spans and diagnostics for invalid tokens.
- [x] Parse expression text into syntax trees using the restricted expression grammar.
- [x] Integrate expression trees into the machine AST for constants, guards, updates and action arguments.
- [x] Expose structural parsing through `Machine.from_file()` and `Machine.from_yaml()` with source maps.
- [x] Map structural and expression errors to SMAL diagnostics, expose `smal validate` and add golden diagnostics for invalid fixtures.

**Done when** valid examples parse and diagnostics identify the offending file, line, and column.

### M2 — Semantic validation and normalized IR

- [x] Evaluate constants before resolving domains. Test forward references, cycles, runtime reads, signed and unsigned limits, and narrowing. Preserve effective bounds and requested widths in the IR.
- [x] Resolve symbols, type-check expressions, validate bounds, and check the transition graph against the [pre-checks](../README.md#pre-checks-step-1-detail).
- [x] Resolve action calls against declarations. Check positional argument counts, types and bounds after simultaneous updates.
- [x] Validate optional final states and preserve their membership in the IR. Reject unknown, duplicate or initial final states and inconsistent outgoing transitions.
- [x] Resolve named guards before overlap checks. Test forward references, composition, name collisions, unknown names, non-Boolean definitions, cycles and equivalence with inline guards.
- [x] Validate fallback groups and [normalize `else` guards](semantics.md#guard-normalization). Test reordered transitions, unrelated events, duplicate and standalone fallbacks, and conflicts with unconditional transitions.
- [x] Check guard overlap over finite domains. Report a witness when two transitions can fire for the same input.
- [x] Lower the AST into an immutable intermediate representation (IR) with stable identifiers and source mappings. Defer equivalent-state warnings until behavioral analysis is available.

**Done when** valid fixtures lower deterministically and invalid fixtures exercise each implemented diagnostic.

### M3 — Reference interpreter and simulation

- [x] Implement dispatch as a pure function of machine, immutable configuration, and event. Return the new configuration, result, and ordered action records.
- [x] Test both [review outcomes](../examples/review/review.smal) and refusal after completion.
- [x] Add programmatic sequence execution and `smal simulate`. Keep host I/O outside the interpreter.

**Done when** the interpreter matches the M0 traces, including refusal and boundary values.

### M4 — State-space estimates and exhaustive exploration

- [x] Expose the [state-space estimate](../README.md#state-space-estimate) through `smal analyze` and run it before exhaustive checks.
- [x] Implement breadth-first search (BFS) for `smal check`. Record predecessors, reachable configurations, and coverage of every modeled input.
- [x] Check invariants, semantic reachability, deadlocks in nonfinal configurations, and dispatch termination. Emit replayable counterexamples and return INCONCLUSIVE on resource exhaustion.
- [x] Generate small bounded machines with Hypothesis. Check that observed configuration counts stay within the estimated bounds.

**Done when** a counter with states counting and full, values 0–3, and inputs increment and reset visits four reachable configurations and checks eight dispatches. Failing fixtures produce shortest input traces.

### M5 — Switch-based C generator

- [x] Draft the reference C API in [counter.h](../examples/counter/counter.h) and [counter.c](../examples/counter/counter.c).
- [x] Define the [backend protocol, generated files and C options](../src/smal/codegen/README.md#in-memory-generation-contract).
- [x] Map machine symbols to unique C identifiers and handle reserved names and prefix overrides.
- [x] Plan and test [C storage and arithmetic types](../src/smal/codegen/README.md#c-type-planning), folded constants and diagnostics for unsupported ranges.
- [x] Emit typed C expressions with safe literal spelling, operand conversions and short-circuit evaluation.
- [x] Lower simultaneous updates, target state changes and ordered action calls into staged C statements with range checks and rollback.
- [x] Assemble declarations, context checks and grouped transition blocks into an immutable C target model.
- [x] Render deterministic C headers and source with Jinja2.
- [x] Expose C generation through `smal generate`.
- [x] Use caller-owned storage, explicit integer widths, and defined arithmetic. Keep generated machines independent and allocation-free.
- [x] Compile with strict warnings and run the M0 traces against generated C.

**Done when** repeated builds produce byte-identical generated source and all example traces pass in C.

### M6 — Behavioral equivalence and v0.1.0

- [x] Build a test harness to restore and inspect complete C configurations and capture action records.
- [x] Implement [`smal verify`](../README.md#verifying-generated-c). Compare initial configurations, then explore reachable reference and target pairs under every modeled input.
- [x] Compare results, state, context, ordered actions and arguments, and errors. Repeat against a standalone sanitizer build.
- [x] Test the checker with deliberately incorrect guards, updates, targets, results, and action ordering. Run generated small machines through the pipeline in CI.

**Release when** the counter and other supported examples pass the full [verification pipeline](../README.md#pipeline), seeded defects yield replayable failures, and incomplete searches never report PASS.

## After v0.1.0

### M7 — Extended event semantics and C options

- [ ] Add internal raises, bounded FIFO queues, and run-to-completion dispatch. Test self-raising loops, queue overflow, and preservation of the original result.
- [ ] Add bounded deferral and replay, then timer activation, cancellation, and expiration inputs.
- [ ] Extend estimates, snapshots, and equivalence comparisons for every new configuration component. Check repeated internal configurations during dispatch.
- [x] Default to [explicit transition records](../src/smal/codegen/README.md#dispatch-strategies) and verify table, matrix and switch dispatch.
- [ ] Add optional debug hooks.

**Done when** each feature passes interpreter and C tests, both backends pass equivalence checks, and release builds omit debug hooks.

### M8 — Developer tooling and packaging

#### Machine validation reports

- [x] Generate a [full report](../README.md#validation-reports) for a machine on stdout or write it to a user-selected file. Support readable text and structured JSON from the same results.
- [x] Identify the input file, SMAL version, commands, options and resource limits. Summarize the overall outcome and counts of passed, failed, inconclusive and skipped checks, errors and warnings.
- [x] Break down the [verification pipeline](../README.md#pipeline) by stage and individual check. Describe what ran, what it examined and what it found. Include relevant bounds, coverage, diagnostic codes, source locations and replayable counterexamples.
- [x] Give each check a PASS, FAIL, INCONCLUSIVE or SKIPPED outcome. Show warnings and errors alongside the outcome so a passing check can still carry warnings. Explain why a check stopped or was skipped, including failed prerequisites.
- [x] Test matching file and stdout results for successful runs, warnings, invalid YAML, semantic errors, failed invariants and exhausted exploration budgets. Keep progress and terminal styling out of report files and JSON output.

#### CLI experience

- [x] Migrate every command to Typer, retaining the individual modules in `src/smal/cli/commands/`. Use Rich consistently for terminal help, diagnostics, progress, tables and report summaries.
- [x] Preserve command names, arguments, exit codes and scriptable output, including simulation JSON Lines. Test interactive terminals, redirected output, disabled color and CI. Document [exit codes and terminal behavior](../README.md#command-line-interface).

#### Interactive simulation study

- [ ] Evaluate a launchable REPL using the existing interpreter. Compare a dedicated `smal repl FILE` command with an interactive mode for `smal simulate`.
- [ ] Prototype loading a machine once, listing events, dispatching one event at a time, inspecting state and context, resetting and quitting. Show the result, changes and ordered effects after each step. Keep the session usable after invalid input.
- [ ] Compare a scripted session against the same event sequence in batch simulation. Record the usability findings and decide whether to ship the REPL. Shipping it is optional.

#### Developer tools and packaging

- [ ] Add trace capture and `smal replay`.
- [x] Render [Mermaid state diagrams](../README.md#mermaid-diagrams) to stdout or a file with `smal diagram`.
- [ ] Add PlantUML and SVG diagrams and document custom Jinja2 templates.
- [ ] Build and test installable packages with end-to-end CLI examples.

**Done when** a clean installation can validate, simulate, generate, verify, diagram and replay a saved failure through the Typer CLI. Terminal and file reports agree on every check, CI output remains scriptable and the REPL decision is documented.

## Future work

- General liveness checks using cycle analysis and explicit fairness assumptions
- Equivalent-state warnings and optional minimization using Hopcroft's algorithm where applicable
- Consider choice and junction syntax if it simplifies real machines. Keep pseudostates out of the canonical IR. Require normalization to preserve guard timing, updates, ordered effects and results.
- Consider history and entry/exit points alongside hierarchical state machines.
- Consider fork and join semantics alongside asynchronous and parallel states.
- Cross-machine communication and cooperation
- Protocol mode with explicit communication channels
- C++ and Rust code generation
