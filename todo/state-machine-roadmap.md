# State machine development and verification roadmap

Keep the `.smal` machine as the source of behavior. Express requirements and expected scenarios independently so they can catch errors in the machine itself. Use the bundled state machines plugin to expose the same operations in the CLI and REPL.

The phases below are proposed work. Check off a phase once its acceptance criteria are met. Existing validation, path analysis, diagrams, and C generation provide starting points.

## 1. Define execution semantics

- [x] Compare the current schemas, path analysis and C templates. Write a [first execution semantics draft](../docs/SMAL_language_specification.md).
- [x] Review startup, event ordering, guard conflicts, actions, completion, internal transitions, failure handling and termination against example traces.
- [ ] Resolve or explicitly exclude hierarchy, concurrency, timing, external effects and numeric edge cases for the first version. Record compatibility decisions for existing machines.
- [ ] Agree on versioned, machine-readable examples with expected traces and diagnostics that each backend can run.
- [x] Choose logical concurrency within a machine and separate it from composition of independent machines.
- [ ] Specify deterministic region ordering and ancestor conflicts. Test shared snapshots, joint commits, fork and join synchronization, and composite exit.
- [x] Use immediate failure with host-managed recovery for the first execution profile.

## 2. Compile machines into a shared intermediate representation

- [ ] Lower validated machines into a typed, backend-independent representation of states, events, guards, assignments and transitions. Preserve source locations and original composite endpoints.
- [ ] Test equivalent shorthand and expanded machines, unsupported constructs and deterministic compilation. Keep diagram visibility separate from execution.

## 3. Build a Python reference interpreter

- [ ] Implement initialization and one run-to-completion step. Expose state, context, actions and diagnostics through Python and `smal simulate`.
- [ ] Replay the Phase 1 examples and verify identical traces across runs without hardware.

## 4. Define scenarios and automate testing

- [ ] Define a scenario format for input sequences, environment responses, and assertions about state, context and outputs.
- [ ] Add `smal test` with a runner interface for the interpreter, generated C, device plugins and hardware. Report the first failing step and expected versus observed values.

## 5. Specify behavioral requirements

- [ ] Design a typed Python and YAML property language. Start with invariants, safety, reachability and response. Define observation points and assumptions for liveness and timing properties.
- [ ] Resolve property references against the machine. Test that a deliberately broken machine fails an independent requirement.

## 6. Explore bounded state spaces

- [ ] Explore reachable configurations under explicit input and context bounds. Check invariants, competing transitions, unreachable behavior and unintended deadlocks.
- [ ] Return replayable counterexamples. Distinguish complete checks within bounds from truncated or unsupported checks.

## 7. Integrate formal verification

- [ ] Define a verification backend contract and structured results for `smal verify`. Keep static checks under `smal validate`.
- [ ] Implement [TLA+ translation and TLC integration](tla_plus_integration.md). Document bounds, environmental assumptions and fairness. Map counterexamples to SMAL events, states and source locations.
- [ ] Compare small models with native exploration and replay failing traces in the interpreter. Evaluate timed verification separately if needed.

## 8. Generate C from the shared representation

- [ ] Generate logical time advancement and next-deadline queries for timed machines. Test polling and optional wakeup hooks against the same virtual clock, including cancellation and rollback. Verify untimed machines incur no timer overhead.
- [ ] Adapt the existing generator and define its runtime interface. Preserve transition selection, numeric checks, action ordering and error behavior.
- [ ] Generate one project runtime for multiple machines. Verify independent state, required features, version metadata, definition fingerprints and compile-time rejection of incompatible runtime APIs.
- [ ] Compare repeated generation with identical inputs and build the artifacts without installed SMAL tooling.
- [ ] Compile fixtures and compare C traces with the interpreter for the same scenarios, including failures.

## 9. Check device trace conformance

- [ ] Normalize device debug records and replay them with `smal verify-trace`. Report the earliest divergence and distinguish missing observations from proven mismatches.
- [ ] Exercise both matching and divergent traces through a simulated device, then physical hardware.

## 10. Maintain machines across releases

- [ ] Add `smal diff` for changes to states, events, guards, actions and transitions. Recheck requirements against both versions.
- [ ] Add `smal coverage` for states, transitions, events, guard outcomes and requirements. Distinguish untested behavior from behavior proven unreachable.

## Separate workstream — machine composition

- [ ] Define how independent machine instances exchange events through explicit interfaces. Specify delivery order, buffering, scheduling and failure handling.
- [ ] Test a controller coordinating two machines with separate contexts and dispatch cycles. Verify replay across machine boundaries.

## Future improvement — hierarchical error recovery

- [ ] Revisit optional handlers that search from the originating state through enclosing composites. Define structured error context and a bounded recovery sequence. Retain fail-stop behavior when no handler applies or recovery fails.

## Future consideration — expression resource analysis

Phase 1 imposes no expression complexity limits and requires no resource estimates. Existing rules for recursion and bounded storage still apply.

- [ ] Explore whether embedded developers would benefit from estimates of expression depth, call depth, worst-case operation counts and temporary storage.
- [ ] Consider optional target-specific limits and diagnostics if resource analysis proves useful.
