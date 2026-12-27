# Debugging SMAL machines

**Proposed architecture.** The debugger and firmware hooks are planned. Today you can [save and replay simulations](../../../docs/cli.md#replaying-a-trace) and [verify generated C](../../../docs/cli.md#verifying-generated-c).

The debugger will help you answer two questions. Why did the machine respond this way? Where did a device first behave differently from the SMAL definition?

## Explain an event

Try the [counter example](../../../examples/counter/counter.smal) with the existing CLI.

```sh
smal simulate examples/counter/counter.smal increment increment increment --save-trace run.jsonl
```

All three inputs leave the machine in `Ready`. The first two increment the counter and emit a display action. The third is refused. In the proposed debugger, selecting that last input and running `explain` would show why.

```text
Step 3   Ready + increment → refused
Guard    count < LIMIT → false (2 < 2)
Context  count stayed at 2
Effects  none
```

You could step back to inspect an earlier configuration, change the next input, or continue to a breakpoint. Stepping back restores simulated state and context. It cannot undo actions on a device.

## How tracing works

A dispatch is one attempt to handle an input event. Both the simulator and generated firmware can record a dispatch for later inspection.

```text
Python interpreter → optional observer ─────────────┐
                                                    ├→ inspect or compare
Generated C → optional hook → capture → decoder ────┘
```

SMAL uses the validated machine definition to translate numeric identifiers into names and point back to the relevant source.

| Trace | What it tells you |
| --- | --- |
| Behavioral | The input, accepted or refused result, resulting state, complete context and ordered effects. This is the existing replay format. |
| Diagnostic | Optional details such as the selected transition, guards evaluated, changed values and runtime errors. These explain how a result was reached. |

A refusal is a completed dispatch with unchanged state and context and no effects. A runtime range error aborts the dispatch. The debugger can show the failing expression without recording staged changes as committed.

## Capture firmware behavior

Tracing will be off by default. When enabled, generated C will call an application hook. You can use a bounded ring buffer or send records through your existing transport. The device stores numeric identifiers so it can leave names and source locations on the host.

| Proposed level | What the device records |
| --- | --- |
| `transitions` | Input, source and resulting state, outcome and selected transition if any |
| `context` | Everything above plus committed context changes |
| `full` | Everything above plus evaluated guards, ordered effects with arguments and error details |

## Find the first difference

The host checks that the capture matches the machine definition, then runs the same inputs through the reference interpreter from a known starting configuration. It reports the first difference with the step, input, field, expected value and observed value.

For example, a device might accept the third increment while the interpreter refuses it. A transition capture can establish that difference. Only a capture with enough context data can establish the device's counter value. The debugger labels reference calculations separately from device observations.

Missing records interrupt comparison until a checkpoint restores the full configuration. The report identifies gaps and unchecked fields. Only complete behavioral records can be exported for ordinary replay from the initial configuration.

See the [implementation plan](IMPLEMENTATION.md) for milestones and acceptance tests.
