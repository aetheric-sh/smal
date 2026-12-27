# Python guide

[Install SMAL](../README.md#installation) and run these examples from the repository root.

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

Python callers can use `smal.core.validation.validate_file(path)` to get the same diagnostics as a list. An empty list means no issues. Warnings go to stderr and do not change the success status. File access errors raise `OSError`.

## Simulate events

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

## Explore reachable configurations

```python
from smal import Machine
from smal.core.exploration import check, estimate
from smal.core.semantics import lower

ir = lower(Machine.from_file("examples/counter/counter.smal"))
print(estimate(ir).configurations)
result = check(ir)
print(result.status, len(result.predecessors), result.dispatches)
```

## Render a Mermaid diagram

Python callers can render the validated declarations without reading the file twice.

```python
from smal.core.validation import analyze_source
from smal.diagramming import render_mermaid

machine, diagnostics = analyze_source("examples/review/review.smal")
if machine is not None:
    print(render_mermaid(machine.source), end="")
```

## Verify generated C

```python
from smal import Machine
from smal.core.semantics import lower
from smal.verification import verify

result = verify(lower(Machine.from_file("examples/counter/counter.smal")), timeout=30)
print(result.status, result.reason, result.trace)
```

## Build a validation report

Python callers can use the same structured results.

```python
from pathlib import Path

from smal.report import build_report

report = build_report(Path("examples/counter/counter.smal"), timeout=30)
print(report.status, report.summary)
for check in report.checks:
    print(check.stage, check.name, check.status, check.detail)
```
