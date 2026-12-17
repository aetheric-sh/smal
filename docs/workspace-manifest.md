# SMAL workspace manifest v1

A workspace combines resource discovery, validation policies, plugins, device targets, and project-specific commands. See the [workspace concept](../todo/workspace-concept.md) and [turnstile manifest](../examples/turnstile.smalws).

A workspace has one UTF-8 YAML file ending in `.smalws`. Its parent directory is the workspace root. The smallest workspace declares its format, display name, and compatible SMAL versions.

```yaml
schema: 1
name: Access Control
supported_smal_version: ">=0.6.6, <0.7.0"
```

A workspace with only these fields adds no resources, policy, or commands. Bundled commands remain available.

## Reading and writing manifests in Python

```python
from smal.core.workspace import Workspace

workspace = Workspace.from_file("examples/turnstile.smalws")
workspace.settings.format = "json"
workspace.to_file("copy.smalws")

text = workspace.to_yaml()
assert Workspace.from_yaml(text) == workspace
```

Use `Workspace(schema_version=1, name="Demo", supported_smal_version=">=0.6.6")` to construct a minimal manifest. The Python field `schema_version` maps to the YAML key `schema`. Serialization omits default values and preserves the model's meaning. YAML comments and formatting are lost.

Reading checks the structure, version expression syntax, relative paths, and validation policy names. It does not compare the installed version, discover files, or import project code. A malformed entry fails strict model validation. Startup uses `Workspace.read_for_startup()` to report individual invalid plugin and target entries and continue with valid providers.

## Workspace management

Run these commands directly in the REPL by omitting the `smal` prefix.

```sh
smal workspace init Board --path ./firmware
smal --workspace ./firmware workspace info
smal --format json workspace validate ./firmware
smal workspace validate ./firmware/Board.smalws --strict
```

`init` defaults to the current directory and its name. Use `--interactive` to prompt for a name. It creates missing directories and refuses to add a second manifest or overwrite an existing one. The generated manifest requires at least the installed SMAL version and recursively discovers `.smal`, `.smalscr`, and `.j2` files.

`info` shows the active workspace, policy defaults and overrides, resource counts, current machine, declared commands, plugin trust and availability, and configured and available targets. Device options are omitted.

`validate` reads the manifest afresh and checks compatibility, policies, resource discovery, default machine loading, providers, targets, and command names and paths. Only explicitly trusted plugins and Python command extensions can load. Validation never dispatches declared commands or opens a target. Invalid declarations and command references fail validation. Startup warnings such as unmatched globs or unavailable providers fail only with `--strict`. Use `resources list` for the inventory and `validate FILE` to check individual machines.

The CLI runs `init` and `validate` without activating an enclosing workspace first. Use global `--format json` for structured diagnostics. Validation defaults to the selected or nearest manifest on the CLI and the active manifest in the REPL. Neither operation changes the active REPL workspace.

### Changing workspaces in the REPL

Start with `smal --no-workspace repl` to skip initial discovery. Within the session, use these commands in sequence.

```text
workspace activate ./firmware
workspace info
workspace reload
workspace deactivate
```

`activate` accepts a directory or manifest file, including when another workspace is active. `reload` rereads the current manifest and refreshes resource discovery, plugins, commands, targets, and policy. Both select the configured default machine if available. `deactivate` clears workspace state and the machine selection and restores standalone commands. The working directory stays unchanged.

Disconnect any active device before changing workspaces. A failed switch leaves the current session in place. As at startup, individual unavailable providers or an unreadable default machine produce warnings and permit activation. Explicit `--format` and plugin trust options apply throughout the session. For a single CLI invocation, select the workspace with `--workspace PATH`.

## Selecting and checking a workspace

Search from the current directory up to the first directory containing a manifest. Stop there, even if activation fails. With no match, run standalone. Use `--workspace PATH` to select a file or directory directly, or `--no-workspace` to skip discovery. The options are mutually exclusive. Reject an ambiguous directory and list the candidate manifests. An explicitly selected file resolves ambiguity.

Read a single YAML mapping with unique keys. Reject unknown top-level keys, unsupported schema versions, and invalid core settings. Report the manifest path and offending field. Validate compatibility before scanning resources, applying defaults, or importing extensions.

| Field | Meaning |
| --- | --- |
| `schema` | Required integer. Version 1 describes the manifest format. |
| `name` | Required nonempty string for display. Scope user-local selections by canonical manifest path so equally named projects stay separate. |
| `description` | Optional string describing the project. |
| `supported_smal_version` | Required quoted version requirement. All comparisons must match the running SMAL version. |
| `resources`, `settings`, `plugins`, `targets`, `commands` | Optional mappings described below. Omission is equivalent to an empty mapping. |

For the example above, 0.6.6 passes and 0.7.0 fails. An incompatible version fails activation as a whole. A one-shot invocation exits nonzero before dispatch. A running REPL retains its previous context. Never silently fall back to another workspace.

> Cannot activate Access Control (access.smalws). Running SMAL 0.7.0. Required range is >=0.6.6, <0.7.0.

## Supported SMAL versions

Use [PEP 440 version specifiers](https://packaging.python.org/en/latest/specifications/version-specifiers/) in `supported_smal_version`. Quote the YAML value so that numeric pins and comparison operators are read as text.

| Example | Accepted releases |
| --- | --- |
| `"==0.6.6"` or `"0.6.6"` | Pin to 0.6.6 |
| `">=0.6, <1, !=0.7.2"` | From 0.6 up to 1, excluding 0.7.2 |
| `"==0.6.*"` | Any 0.6 release |
| `"~=0.6.6"` | At least 0.6.6 within the 0.6 series |
| `">=0.7.0rc1, <0.8"` | Include prereleases starting at 0.7.0rc1 |

SMAL also accepts the original space-separated comparisons such as `">=0.6.6 <0.7.0"`. Use commas for new manifests. Bare pins are a SMAL shorthand. Caret ranges and `||` alternatives are unsupported.

Use `workspace.supports_smal_version("0.6.6")` to test a release. Prereleases are excluded unless the requirement explicitly opts in. Reading the manifest checks syntax only.

## Resources and settings

```yaml
resources:
  machines: ["machine.smal", "readers/**/*.smal"]
  scripts: ["scripts/*.smalscr"]
  templates: ["templates/**/*.j2"]
settings:
  format: text
  machine: machine.smal
```

Each resource type accepts a list of workspace-relative paths or glob patterns. Activation automatically expands them, including recursive `**` matches. Use the relative file path as the resource identifier. Deduplicate repeated matches and sort by path. Files outside the declared patterns remain available as explicit command inputs. A workspace can contain zero machines.

Resolve manifest paths from the root, reject absolute paths and paths escaping the root, and never change the caller's working directory. Warn on missing resources or unmatched patterns. Discovery makes resources available without executing scripts, opening connections, or selecting every machine.

- **Output.** An explicit `--format` overrides `settings.format`, which accepts `text` or `json`. The fallback is `text`.
- **Machine.** An explicit selection wins. Both frontends use `settings.machine` if set. It must identify a discovered machine. Warn and leave the selection empty if the default is unavailable. Commands requiring an explicit file retain that requirement.

### Using discovered files

Run `smal resources list` to see the workspace inventory. Filter with `smal resources list machines`, `scripts`, or `templates`. In a REPL, omit the `smal` prefix. The inventory is a snapshot of paths at activation. Run `workspace reload` to discover newly added files.

File arguments such as `validate` prefer an existing path in the caller's working directory and otherwise resolve a declared identifier from the workspace. Use `machine switch` with a relative identifier or unique machine name. Discovery and switching leave personal caches unchanged. The default machine loads during startup. A failed load produces a warning and leaves the active selection empty.

Use `script view` or `script run` with the relative path of a declared `.smalscr` file. Python scripts require explicit `script load` before running by cached name. The `code generate` command accepts discovered template paths. For example, start the turnstile session from the repository root after reviewing the driver.

```sh
smal --workspace examples --trust-plugin examples/turnstile_driver.py repl
```

```text
resources list
connect bench
script run scripts/cycle.smalscr
debug run
disconnect
code generate templates/summary.txt.j2
```

## Validation policy

Add `rules` and `corrections` to the same `settings` mapping as `format` and `machine`.

```yaml
settings:
  rules:
    default: enforce
    overrides:
      all-states-must-be-reachable: disable
  corrections:
    default: disable
    overrides:
      hide-composite-to-initial-substate-transitions: enforce
```

Resolve each rule and correction independently. A named override wins over its group's default. An omitted default means `inherit`. Reject unknown rule or correction names and invalid policy values when reading the manifest so a typo cannot silently weaken the project policy.

| Effective policy | Ordinary machine validation | With `--enforce-rules` |
| --- | --- | --- |
| `enforce` | Always apply | Always apply |
| `disable` | Always skip | Always skip |
| `inherit` | Skip | Follow the user's enabled settings |

Schema validation always runs. SMAL applies selected corrections in memory before evaluating the selected rules. The same policy applies to all machine files handled by the workspace, including explicit paths. Loading a machine for use in a session, a diagram, code generation, or debugging follows the right-hand column. Template validation is independent of machine policy.

For example, the policy above runs every rule except reachability, even for a plain `smal validate machine.smal`. Adding `-e` cannot re-enable reachability. A named `inherit` override would instead allow the personal setting to decide when `-e` is present.

Use `rules list` and `corrections list` in the REPL to compare personal settings with workspace policy. Explicit enable and disable commands update personal preferences. Workspace enforcement never writes those preferences or changes source files. Use `smal --no-workspace validate machine.smal` to run a standalone schema check.

## Plugin discovery

```yaml
plugins:
  firmware:
    path: extensions/firmware.py
  board:
    entry_point: acme.board
```

Each workspace alias identifies one source. A local `path` must resolve to a Python file within the workspace, including after following symlinks. An `entry_point` must match exactly one installed factory in the `smal.plugins` group. SMAL does not install dependencies or scan undeclared Python files.

Local modules export `get_plugin()` or the legacy device hooks described below. Installed packages can expose the same factory using the following entry in their own `pyproject.toml`.

```toml
[project.entry-points."smal.plugins"]
"acme.board" = "acme_board:get_plugin"
```

SMAL skips external providers by default. Review their code and dependencies before granting trust. Approved providers execute in the SMAL process with your permissions, including when listing help. Trust flags apply only to this invocation or REPL session. They can be repeated. CLI file arguments resolve from your current directory. Manifest paths resolve from the directory containing the manifest.

```sh
# From the workspace root, display commands from both reviewed providers.
smal --trust-plugin extensions/firmware.py --trust-entry-point acme.board --help

# Start a session with just the local provider approved.
smal --trust-plugin extensions/firmware.py repl
```

The first declaration of a source wins. Failed or skipped providers produce warnings on stderr. The [plugin contract](../todo/workspace-plugins.md) describes factory results, capabilities and command registration.

## Persistent trust

Review the code and its dependencies before saving an approval. The same file approval applies to plugin and command factories. A workspace cannot grant itself permission to run Python.

```sh
smal trust add extensions/firmware.py
smal trust add --entry-point acme.board
smal trust list
smal trust remove extensions/firmware.py
smal trust remove --entry-point acme.board
```

SMAL saves approvals in `trust.json` in the user's SMAL application data directory. File approvals cover the resolved absolute path and SHA-256 digest of the source bytes. Moving or editing a file requires another review and `trust add`. Installed entry points are matched by name, distribution, version and factory target. This does not verify package contents or imported dependencies. Trusted code runs in process with your permissions.

CLI trust operations skip workspace startup. In the REPL, run `workspace reload` after changing approvals. Removing an approval cannot undo code that has already run. Restart the session to clear previously imported code. Explicit session flags take precedence over saved approvals and stay in effect until exit. `--trust-extension FILE` is an alias of `--trust-plugin FILE`.

## Device targets

A target names a connection configuration. Its `plugin` must reference a successfully loaded alias declared under `plugins`. Each driver validates its own `options`. SMAL warns about unavailable targets and keeps the other targets usable. Activation never calls `connect`.

```yaml
plugins:
  board:
    path: extensions/board.py
targets:
  bench:
    plugin: board
    options: {port: /dev/ttyUSB0, baudrate: 115200}
  spare:
    plugin: board
    options: {port: /dev/ttyUSB1, baudrate: 115200}
```

After reviewing the driver, start `smal --trust-plugin extensions/board.py repl`. Use the following REPL commands to list targets, open one, inspect the connection, and send a message if the device supports messaging.

```text
targets list
connect bench
cinfo
msg send status
disconnect
connect spare -p baudrate=9600
disconnect
```

Use `targets info bench` to inspect the configured provider without opening hardware. The REPL owns a connection from `connect` until successful `disconnect` or session exit. The CLI supports `cinfo --target bench`, `msg send --target bench status`, and `debug run --target bench --machine Turnstile`. These operations open a temporary connection when there is no active session connection. An explicit target must match any existing connection. Binary replies use URL-safe Base64 in JSON.

For debug harvesting, `--machine` accepts an explicit file or the name of a machine declared in workspace resources. With no argument, SMAL uses the active machine, then the workspace's `settings.machine` path. An explicit selection for one operation leaves the REPL selection unchanged.

A `-p` override on `connect` applies to one connection. Disconnect before switching targets. With a machine loaded, `debug run` uses the connected device's optional harvesting API. An explicit module override cannot replace a workspace target's hooks during a session.

A trusted local module without `get_plugin()` can supply legacy `connect(**options)` and `harvest(machine, device, **kwargs)` functions and optionally `send_msg(device, content, **kwargs)`. The adapter passes the original device to these hooks. Legacy options are forwarded as keyword arguments and checked by the module at connection time. Existing `connect -m FILE` and REPL-specific `CMD_SETS` remain available through the legacy module workflow.

## Workspace commands

```yaml
commands:
  check:
    run: validate
    args: ["machine.smal"]
  flash:
    path: extensions/flash.py
```

**Predefined invocations** use `run` to name a registered bundled or plugin command. The optional `args` list supplies fixed string tokens without shell expansion. File arguments parsed as Python paths resolve from the manifest directory. The invocation accepts no additional arguments and returns the target's response. Chaining workspace commands and invoking core management commands such as `trust` are disabled.

**Python extensions** use a workspace-relative `.py` path. Export a zero-argument `get_command()` factory returning a shared `Command` with the declared name. For example, a small extension can adapt a bundled command.

```yaml
commands:
  inspectfile:
    path: extensions/inspectfile.py
```

```python
from dataclasses import replace

from smal.core.command import Command
from smal.plugins.bundled.state_machines.validate import VALIDATE


def get_command() -> Command:
    return replace(VALIDATE, name="inspectfile", aliases=("inspectsmal",))
```

After reviewing the file, run `smal --trust-extension extensions/inspectfile.py inspectfile machine.smal` or save an approval with `smal trust add extensions/inspectfile.py`. Extensions provide their own parser, inputs, handler, and aliases. Activation checks declarations and builds parsers without dispatching handlers. A name or alias collision rejects the contribution and leaves earlier commands available.

Use `smal commands list` to see the active registry and `smal commands info check` to inspect an individual command. In the REPL, use `workspace reload` after edits. Deactivation removes the workspace's commands and aliases.

## Turnstile acceptance example

From the [examples directory](../examples/), activating the example workspace should discover `machine.smal` and select it as the initial machine. Running `smal --format json check` checks the same file as `smal --format json validate machine.smal` in that workspace. Both enforce every rule and skip corrections. Running `smal --no-workspace validate machine.smal` should perform the standalone schema check.
