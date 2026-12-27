# SMAL

![SMAL logo](assets/smal_logo.svg)

SMAL (State Machine Abstraction Language) lets you describe a finite state machine in YAML, try it in Python and generate allocation-free C11. You can check invariants and compare the compiled implementation with the interpreter for every reachable state, context and input.

## Installation

Use Python 3.11 or later. To install the version described here, run these commands from the repository root in a virtual environment.

```sh
python -m pip install .
smal --version
```

For a published release, install `smal-lang` from PyPI. If you use uv in this checkout, run `uv sync --locked` and prefix commands with `uv run`.

**Upgrading from v0.6.6 or earlier?** Migration is manual. Rewrite your machine files using the [current syntax](docs/language.md), update scripts to use the [CLI commands](docs/cli.md) and regenerate C into a fresh directory. Compare simulations with your expected behavior before replacing existing code.

## Try the turnstile

The [turnstile](examples/turnstile/turnstile.smal) starts locked. Try pushing before and after inserting a coin.

```sh
smal validate examples/turnstile/turnstile.smal
smal simulate examples/turnstile/turnstile.smal push coin push
```

| Input | Result | State after input | Actions in order |
| --- | --- | --- | --- |
| `push` | refused | Locked | None |
| `coin` | accepted | Unlocked | `unlock()`, `beep()` |
| `push` | accepted | Locked | `lock()` |

The simulator writes one JSON object per input. It records actions for the host application to perform. A refused input leaves the machine unchanged.

## Save and replay a run

Capture a simulation before changing a machine, then replay it to check that the same inputs still produce the expected results.

```sh
smal simulate examples/turnstile/turnstile.smal push coin push --save-trace run.jsonl
smal replay examples/turnstile/turnstile.smal run.jsonl
```

Replay stops at the first difference in the result, state, context or ordered actions. You can also [save and replay a counterexample](docs/cli.md#saving-a-counterexample) from `check` or `verify`.

## Check and generate a machine

The [counter](examples/counter/counter.smal) has one state and a count from zero through two. Each of its three reachable configurations accepts or refuses three possible inputs. That gives the checker nine dispatches to examine.

```sh
smal check examples/counter/counter.smal
smal generate examples/counter/counter.smal -o build/counter
```

Generation writes `counter.h` and `counter.c`. The caller owns the machine's storage. You can generate these files without a compiler.

## Customize generated code

Use a trusted Jinja template to generate your own files. This [example](examples/templates/enums.h.j2) imports SMAL's enum macro and writes `build/host/enums.h`.

```sh
smal generate examples/counter/counter.smal -o build/host --template examples/templates/enums.h.j2
```

See [custom templates](docs/cli.md#custom-templates) for file naming, local imports and the [built-in macros](src/smal/codegen/README.md#composing-c-templates).

## Verify generated C

Install a C11 compiler with AddressSanitizer and UndefinedBehaviorSanitizer support for `verify` and full validation reports. SMAL uses `cc` by default. Set `CC=gcc` to select GCC.

```sh
smal verify examples/counter/counter.smal
smal report examples/counter/counter.smal --format json -o build/report.json
```

Verification generates fresh C in a temporary directory and checks both strict and sanitized builds against the interpreter. A pass covers the modeled inputs and reachable configurations for the selected dispatch strategy. Host I/O and requirements missing from the model remain outside that check. If a limit stops exploration early, SMAL reports `INCONCLUSIVE`.

## Documentation

- [Language reference](docs/language.md) and [execution semantics](docs/semantics.md)
- [CLI commands, options and exit codes](docs/cli.md)
- [Python examples](docs/python.md) and [C backend guide](src/smal/codegen/README.md)
- [Example machines and expected traces](docs/semantics.md#reference-traces)
- [Roadmap](docs/roadmap.md), [changelog](CHANGELOG.md) and [MIT license](LICENSE)

## Development

Run the CI checks from the repository root with uv, Bash and GCC.

```sh
uv sync --locked
uv run ruff check src tests
uv run ruff format --check src tests
CC=gcc uv run pytest --cov
CC=gcc bash tests/smoke_install.sh 3.12
```

The smoke test builds a source distribution and a wheel, installs the wheel in a temporary virtual environment outside the checkout and exercises every CLI command. Pass a Python version to select the test interpreter. CI runs on Python 3.11 and 3.12.
