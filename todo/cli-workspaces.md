# SMAL runtime, plugins, and workspaces

The CLI and REPL use the same runtime to resolve and execute commands and render their responses. State machines, diagramming, and codegen are bundled plugins. Incompatible SMAL versions fail workspace activation. Within compatible workspaces, commands and plugins load on a best-effort basis. When a contribution is unavailable or fails validation or loading, warn the user and continue with the commands that loaded successfully.

## 1. Define the command and response contracts

Start with `validate FILE [-e|--enforce-rules]`. The first milestone works without a workspace or external plugin loader. Paths below are relative to `src/smal/` unless otherwise indicated.

### 1a. Make a command callable without a terminal

- [x] In `core/command.py`, define a command's canonical name, aliases, help, argument parser factory, typed input and output models, and handler. Reuse the cmd2 argument definitions for flags, defaults, and completion. Convert the parsed namespace to typed input once.
- [x] In `core/context.py`, create a fresh context per one-shot invocation and reuse one throughout a REPL session. Start with the registry, optional workspace, and output format. Add history and active connections as their commands migrate.
- [x] In `core/render.py`, define a response with an explicit outcome, typed data, and diagnostics with severity, message, and optional code and source location. Handlers return responses without printing or exiting.
- [x] Render plain text by default. Allow command-specific text formatting and provide a common JSON representation for both success and failure. Test both renderers against the same response, including paths and multiple diagnostics.

### 1b. Extract validation into the bundled state machines plugin

- [x] Move `ValidateArgs` and the machine validation logic from `repl/cmd_sets/validate.py` behind a handler in `plugins/state_machines/`. Preserve file completion, supported extensions, YAML parsing, and `Machine.model_validate`.
- [x] Scope rule suppression to the current validation. Schema validation skips analysis. Only `--enforce-rules` calls `Machine.analyze()`, which applies configured corrections and rules. Test that invalid input leaves both in-memory and persisted settings unchanged, then run with `--enforce-rules` in the same session.
- [x] Preserve Jinja template validation under the same command. Translate `SMALValidationResult` into diagnostics, retain codes and locations, and derive the outcome from `ok`. Keep Rich reports and spinners out of the handler.
- [x] Test the handler directly with valid and invalid machines and templates, missing files, and unsupported extensions. Isolate persisted settings in a temporary directory.

## 2. Share registration and dispatch across the CLI and REPL

### 2a. Register commands once

- [x] In `core/registry.py`, register, list, and resolve commands by name or alias. Track the providing plugin. Reject duplicate names and alias collisions before changing the registry, and identify both providers in the diagnostic.
- [x] Create a shared runtime factory that registers the bundled state machines plugin. Test that two runtimes have independent registries and that resolving an alias returns the same command as its canonical name.
- [x] Distinguish command aliases from persisted cmd2 aliases that expand to a command plus arguments. Registered commands take precedence over persisted aliases. cmd2 rejects collisions with built-ins and existing command sets.

### 2b. Connect both frontends

- [x] Add an entry point under `cli/` and update `[project.scripts]` in the repository's `pyproject.toml`. Parse global options before dispatch. Launch the REPL for `smal` and `smal repl`. Keep top-level help noninteractive.
- [x] For one-shot commands, pass the remaining argument tokens directly to the command parser. Preserve spaces, literal quotes, pipes, and redirection characters. Avoid starting the REPL or running its startup hooks.
- [x] In `repl/repl_main.py`, replace direct registration of `ValidateCmdSet` with a cmd2 adapter for registered commands. Keep existing command sets available. Let cmd2 handle interactive syntax, help, and completion.
- [x] Route both adapters through the same typed input conversion, handler, and renderer. Keep command failure separate from cmd2's signal to end the session.

### 2c. Verify the first milestone

One-shot behavior for integration tests in `tests/` follows.

| Invocation | Expected behavior | Exit |
| --- | --- | --- |
| `smal validate --help` | Show file and rule options without running validation | 0 |
| `smal validate valid.smal` | Print a plain text success report | 0 |
| `smal --format json validate invalid.smal` | Write one JSON response containing validation diagnostics to stdout | 1 |
| `smal validate missing.smal` | Identify the file and explain the read failure | 1 |
| `smal validate` or an unknown command | Send a usage error to stderr | 2 |

- [x] Run the installed console script in subprocesses and check stdout, stderr, and status separately. Include a filename with spaces and literal shell metacharacters. Verify JSON parses without stripping banners, ANSI escapes, or progress messages.
- [x] Exercise the same fixtures through cmd2 in one session. Compare outcomes and diagnostics, check alias dispatch, help, and file completion, and run a successful command after a failure.
- [x] Smoke-test both REPL launch forms and an unmigrated command. Document invocation syntax, format selection, and exit codes before starting workspace discovery.

## 3. Load workspace configuration

See the [workspace concept](workspace-concept.md) and [manifest format](../docs/workspace-manifest.md).

- [x] Implement the `*.smalws` manifest parser in `core/workspace.py`. Include workspace identity, supported SMAL versions, plugin and command contributions, and defaults such as the output format.
- [x] Discover the nearest workspace from the current directory. Support explicit selection with `--workspace PATH` and disabling discovery with `--no-workspace`. Resolve manifest paths relative to the workspace root.
- [x] Check compatibility before applying settings or loading contributions. Test that incompatible activation fails in both frontends, reports the workspace, running version, and required range, and leaves no partial workspace state.
- [x] Automatically discover workspace-defined resources on activation. Verify that machines, scripts, and templates are available without manual registration.
- [x] Support workspace enforcement and disabling of validation rules and corrections. Specify how unset policies and `--enforce-rules` interact. Test conflicting personal settings and confirm stored preferences remain unchanged.
- [ ] Keep remembered selections and history in user-local state. Define how workspace defaults and remembered selections apply to plugin-specific state, including the active machine.

## 4. Load workspace contributions independently

See the [workspace plugin design](workspace-plugins.md) for provider discovery, device capabilities, and target configuration.

- [x] Register predefined command invocations and executable extensions in both frontends. Check trust before importing executable code. Test a predefined invocation with a missing target and an untrusted extension alongside working commands.
- [x] Validate each contribution before publishing its commands. If it is missing, invalid, or fails to load, identify it and explain the failure in a warning. Continue loading the remaining contributions.
- [x] Send one-shot startup warnings to stderr so JSON responses on stdout remain parseable. Return a failure status if the command the user asked to run is unavailable.
- [x] Verify startup with one working contribution and one broken contribution. Confirm that bundled commands and the working contribution are available in both frontends.

## 5. Migrate bundled capabilities and finish external plugin installation

- [x] Register diagramming in the bundled state machines plugin. Verify diagram generation through both frontends.
- [ ] Migrate code generation to the bundled plugin contract and verify both frontends.
- [ ] Exercise the contract with a small external plugin, then implement validation, installation, and persistence in `plugins/install.py`. Apply workspace trust before automatically importing external Python modules and report skipped contributions through the same warning path.
- [ ] Define how existing target modules and their cmd2 command sets fit into the plugin model. Verify module command dispatch and document workspace setup and plugin loading.

The first milestone is `validate` registered by the bundled state machines plugin and working through both frontends. The second is a workspace that reports a broken contribution while its bundled and working workspace commands remain available.

## 6. Scaffold workspaces and contributions

### 6a. Workspace templates

- [ ] Define a workspace template contract and registry that bundled and future third-party templates can share.
- [ ] Add template selection to `workspace init`, for example `smal workspace init MyProject --template embedded`.
- [ ] Provide a `minimal` template that preserves the current manifest-only initialization behavior.
- [ ] Provide a `state-machine` template with a starter machine and a predefined validation command.
- [ ] Provide an `embedded` template with a manifest, `machines/machine.smal`, `scripts/`, `templates/`, `plugins/device.py`, `commands/flash.py`, and a README. Demonstrate device connections, messaging, and debugging.
- [ ] Test generated workspaces in the CLI and REPL. Verify resource discovery, validation, overwrite protection, and explicit trust for generated Python files.

### 6b. Add components to an existing workspace

- [ ] Generate starter files and update the manifest without overwriting existing files or duplicating declarations.
- [ ] `workspace add plugin my_device` creates and registers a plugin.
- [ ] `workspace add command flash` creates and registers a Python command extension.
- [ ] `workspace add machine controller` creates a discoverable machine.
- [ ] `workspace add script startup` creates a discoverable script.

## 7. Inspect plugins and diagnose workspaces

- [ ] Add `plugins list` to show declared plugins and their availability.
- [ ] Add `plugins info my_device` to inspect provider metadata, commands, and device capabilities.
- [ ] Add `workspace doctor` to explain configuration, discovery, and trust issues and suggest fixes.

## 8. Follow-up roadmap in priority order

- [ ] Extend script execution and automation across the CLI and REPL.
- [ ] Define workspace packaging and distribution.
- [ ] Add dependency management to the plugin installation work in section 5.
