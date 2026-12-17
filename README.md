<h1 align="center">
  <img src="https://raw.githubusercontent.com/jbaileydev/smal/master/src/assets/smal_logo.svg" width="300">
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

**SMAL (State Machine Abstraction Language)** is a compact, human‑readable YAML DSL for defining fully functional state machines that are:

- **Simple** — easy to write, easy to read  
- **Robust** — validated, structured, and type‑safe  
- **Debuggable** — designed for real firmware workflows  

A `.smal` file describes your entire state machine — states, events, transitions, commands, messages, and error handling — in a clean, declarative format. From that single source of truth, SMAL can generate:

- **C, C++, and Rust firmware code**
- **A Mermaid state machine diagram and transition-action table**
- **Debug structures** for introspection and tooling
- **Human-readable reports** for developers and QA

SMAL is built for embedded systems, audio devices, wearables, robotics, and any environment where clarity, determinism, and debuggability matter.

SMAL also ships an interactive REPL CLI (`smal`) for working with your state machines directly from the terminal — load and validate `.smal` files, generate code and diagrams on demand, and connect to a live device to send messages and run scripted command sequences against it.

## Running commands

Start an interactive session with `smal` or `smal repl`. Use `help` to list commands and `help validate` for validation options. You can also run validation directly from the shell.

```sh
smal validate "my machine.smal"
smal validate --enforce-rules machine.smal
smal --format json validate template.j2
```

Machine validation always checks the schema and applies any [workspace-enforced rules and corrections](docs/workspace-manifest.md#validation-policy). Add `-e` or `--enforce-rules` to include personally enabled checks where the workspace inherits your settings. Workspace-disabled checks stay off. Validation leaves the input file and rule settings unchanged.

Place `--format text` (the default) or `--format json` before the command. One-shot JSON validation writes one object with `ok`, `data`, and `diagnostics` to stdout. The exit status is 0 for success or help, 1 for validation or file errors, and 2 for usage errors. Usage errors go to stderr. Other commands remain available in the REPL.

### Workspace resources

Use `smal resources list` to see discovered machines, scripts, and templates. Run `smal --workspace examples resources list machines` to list just the example machines. See [using discovered files](docs/workspace-manifest.md#using-discovered-files) for a complete turnstile session.

### Workspace commands and trust

Run `smal --workspace examples check` to validate the turnstile through its [workspace command](docs/workspace-manifest.md#workspace-commands). Use `smal commands list` and `smal commands info NAME` to inspect registered commands.

After reviewing a Python plugin or command extension, save its approval with `smal trust add FILE`. Inspect or revoke [persistent approvals](docs/workspace-manifest.md#persistent-trust) with `smal trust list` and `smal trust remove FILE`. Edited files require fresh approval.

### Workspace devices

Try the simulated turnstile from the repository root after reviewing [its driver](examples/turnstile_driver.py).

```sh
cd examples
smal --trust-plugin turnstile_driver.py targets list
smal --trust-plugin turnstile_driver.py targets info bench
smal --trust-plugin turnstile_driver.py cinfo --target bench
smal --trust-plugin turnstile_driver.py --format json msg send --target bench coin
smal --trust-plugin turnstile_driver.py debug run --target bench --machine Turnstile
```

Each shell invocation opens its own connection for device operations and attempts to close it on success or failure. Listing or inspecting configured targets leaves hardware closed. The simulator starts locked with an empty log on each new connection.

To see the transitions from a sequence of messages, start `smal --trust-plugin turnstile_driver.py repl` in the same directory and use one session.

```text
connect bench
msg send coin
msg send pass
debug run
disconnect
```

See [device targets](docs/workspace-manifest.md#device-targets) for provider configuration and machine selection.

# ✨ Features

### 🧩 YAML-based DSL  
Define states, events, transitions, actions, etc. in a clean, expressive format.

### 🔧 Multi-language code generation  
Generate firmware-ready code in **C**. **C++** and **Rust** planned for future release.

### 🖼️ Mermaid diagram generation

Generate Markdown containing a Mermaid state diagram and a transition-action table. Use `--machine` with a file or machine name, or omit it to use the active machine.

```bash
smal diagram ./out --machine examples/machine.smal --title --orientation tb
smal --workspace examples diagram ./out --force
```

The default layout runs left to right (`lr`). Choose `tb` for top to bottom. Use `--open` to launch the default Markdown viewer and `--force` to replace an existing file.

### 🐞 Debug-friendly  
SMAL includes a structured debug layout that maps cleanly to firmware and tooling.

### 📬 Generic Messaging
A simple interface for defining how to communicate with your embedded device is provided so you can add comms directly to the REPL!

### 📝 Scripting
Want to write structured sequences of messages that you can send with a single command? SMAL provides that with an easy, YAML-based script structure (`*.smalscr`) that works seamlessly with your messaging paradigm of choice.

### 🛠️ Extensible  
Add custom generators, validators, or analysis tools.

# 📦 Installation

```bash
pip install smal-lang
```

Or, using [uv](https://docs.astral.sh/uv/):

```bash
uv tool install smal-lang   # install the `smal` CLI globally
uv add smal-lang            # or add it as a project dependency
```

# 🚀 Quick Start

Start a REPL with the [turnstile workspace](examples/turnstile.smalws) from the repository root.

```bash
smal --workspace examples repl
```

At the prompt, run `diagram ./out` to render the default machine in `out/turnstile_diagram.md`. Run `code generate <template> -o <output_dir>` to generate firmware code from the same file.

# 📄 License

MIT — see [LICENSE](LICENSE). See [CHANGELOG.md](CHANGELOG.md) for release history.
