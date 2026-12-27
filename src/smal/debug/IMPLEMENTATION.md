# Debugger implementation plan

**Status — proposed.** Deliver [execution inspection and device comparison](README.md) in stages. Keep existing simulation output, replay files and uninstrumented C compatible throughout.

## 1. Observe dispatches

- Add an optional observer to the [reference interpreter](../core/interpreter.py). Keep observation independent of the CLI, storage and device protocols.
- Assign transition IDs from canonical machine order before C dispatch selection. Map IDs to source spans and use the same mapping for all backends.
- Record evaluated guards, the selected transition, committed changes and ordered effects. Preserve short-circuit evaluation and simultaneous updates. Capture range failures with their source spans and propagate the original error.
- Keep diagnostic details separate from `Step` and the [existing trace format](../cli/traces.py).

**Acceptance** — Run identical inputs with tracing on and off. Compare results, configurations, effects and errors. Cover fallback guards, refusals, self-transitions and failures while evaluating action arguments.

## 2. Explain and navigate simulations

- Build a session in `smal.debug` around immutable configurations and input history. Keep terminal rendering in `smal.cli`.
- Start with `send`, `explain`, `context`, `history`, `back` and `reset`. Add recorded input stepping, breakpoints and watches after navigation works.
- Reuse existing trace readers and writers. Save the active history when a new input replaces the remaining recorded inputs.

**Acceptance** — Reproduce the README counter refusal, step back, send `reset` and replay the saved branch with the existing CLI.

## 3. Instrument generated C

- Add opt-in trace levels to the [C backend](../codegen/README.md). Generate a callback with caller-owned context. Keep timestamps and transport application-defined.
- Emit observations at existing evaluation and commit points. Avoid extra guard evaluations, heap allocation and persistent changes to machine snapshots.
- Compile out all tracing when disabled. Keep the default generated API unchanged.

**Acceptance** — Extend the [verification harness](../verification/harness.py) to compare behavior with tracing off and at each level for table, matrix and switch dispatch. Check transition IDs and ensure failed dispatches publish no committed updates or effects.

## 4. Define portable captures

- Specify a versioned binary format with explicit widths, byte order, record lengths and identifier limits. Share the format definition between the C encoder and Python decoder.
- Include a fingerprint of the canonical machine and ID mapping, trace level, optional clock units and starting configuration. Add sequence numbers and checkpoints for recovery after data loss.
- Offer a caller-owned ring buffer with overwrite reporting. Keep transport separate from encoding.

**Acceptance** — Decode captures produced by compiled C against fixed test vectors. Test wraparound, overwritten entries, truncation, unsupported versions, unknown IDs and machine mismatches.

## 5. Compare device runs offline

- Add file-based decoding and comparison. Reuse replay comparisons for complete observations and compare only captured fields for partial traces.
- Report the first divergence with source location, reference and device values, missing fields and gaps. Resume after loss only from a valid checkpoint.
- Reject incompatible captures before resolving symbols. Distinguish incomplete evidence from a verified match.

**Acceptance** — Compare a matching capture, inject a single wrong result and locate the exact dispatch. Confirm that a missing record or unavailable field cannot produce a full-match claim.

## Later work

Add live device adapters and graphical inspection once offline captures are reliable. Keep legacy 0.6.6 decoding isolated if compatibility is needed.
