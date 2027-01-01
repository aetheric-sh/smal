# Debugging SMAL machines

Use **`smal debug`** to step through a simulation and see why an event was accepted or refused. Use **`smal compare`** when firmware behaves unexpectedly and you want to find the first difference between a recorded device run and the SMAL definition.

## Explain an event

Start the [counter example](../../../examples/counter/counter.smal) from the repository root.

```sh
smal debug examples/counter/counter.smal
```

At the debugger prompt, enter these commands.

```text
send increment
send increment
send increment
explain
```

The first two increments raise `count` to 2. The third is refused because `count < LIMIT` is now false (`2 < 2`). The counter stays at 2 and emits no display action.

Try a different third input. Enter `back`, then `send reset`. Use `save branch.jsonl` to keep this sequence and `quit` to exit. Rewinding changes only the simulation.

| To do this | Use |
| --- | --- |
| Inspect the current values or past inputs | `context`, `history` |
| Rewind one input or return to the start | `back`, `reset` |
| Step through a saved run | Start with `smal debug FILE --trace branch.jsonl`, then use `step` or `continue` |
| Stop after an event, on reaching a state or when a value changes | `break increment`, `break Ready`, `watch count` |

Type `help` for all commands. Press **Tab** to complete commands, names and paths when Python’s `readline` module is available.

## Capture firmware behavior

Tracing is off by default. Generate C with `--trace full` to record transitions, context changes, guards, effects and errors.

```sh
smal generate examples/counter/counter.smal -o generated --trace full
```

The generated C encodes each record. Your application supplies a callback that copies the bytes to storage or sends them to the host. The host uses the same machine definition to replay the captured inputs and compare results offline.

```mermaid
flowchart TD
    subgraph Device
        C[Generated C machine] -->|Binary records| W[Application callback]
    end
    subgraph Host
        F[Capture file] --> D[SMAL decoder]
        M[Machine definition] --> D
        M --> R[Reference interpreter]
        D -->|Starting snapshot and inputs| R
        D -->|Device observations| A[smal compare]
        R -->|Expected observations| A
    end
    W -->|Save or transfer| F
```

<details>
<summary>Example C callback for an open binary file</summary>

```c
#include "counter.h"
#include <stdio.h>

static void record(void *user, const uint8_t *bytes, size_t size)
{
    fwrite(bytes, 1, size, user);
}

void run(FILE *file)
{
    counter_t machine;
    counter_trace trace = { .write = record, .user = file };
    counter_init(&machine);
    counter_start(&trace, &machine, 0);
    counter_dispatch_traced(&machine, COUNTER_EVENT_INCREMENT, &trace);
    counter_end(&trace);
}
```

Open `run.bin` in binary write mode, call `run`, then check for write errors and close the file. Use `counter_dispatch_traced` for every input. For longer runs, call `counter_checkpoint` periodically so comparison can resume after lost records.

</details>

## Find the first difference

Once the capture is on the host, run the comparison. Use `decode` to inspect individual records as JSON.

```sh
smal compare examples/counter/counter.smal run.bin
smal decode examples/counter/counter.smal run.bin
```

- **MATCH** means every recorded dispatch agreed with the reference in a complete, full-level capture.
- **DIVERGENCE** identifies the first difference, the expected and observed values, and the source location when available.
- **INCOMPLETE** means the evidence cannot establish a match. Lower trace levels (`transitions` or `context`), gaps and missing end records can cause this.

The decoder rejects captures from a different machine definition. See the [binary format](FORMAT.md) for record layouts and identifiers.
