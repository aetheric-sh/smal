# SMAL workspace manifest v1

Workspace selection, compatibility checks, output format defaults, and plugin discovery are implemented. Resource discovery, validation policy enforcement, and standalone workspace command declarations remain proposed behavior. See the [workspace concept](../todo/workspace-concept.md) and [turnstile manifest](../examples/turnstile.smalws).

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
- **Machine.** An explicit selection wins. The REPL next considers a valid remembered selection for this workspace. Both frontends then use `settings.machine` if set. It must identify a discovered machine. Warn and leave the selection empty if the default is unavailable. Commands requiring an explicit file retain that requirement.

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

Schema validation always runs. Apply selected corrections in memory before evaluating selected rules. Preserve the existing behavior of commands that already analyze machines for inherited settings. Never rewrite personal settings or source files to enforce policy.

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

A `-p` override applies to one connection. Disconnect before switching targets. With a machine loaded, `debug run` uses the connected device's optional harvesting API. An explicit module override cannot replace a workspace target's hooks during a session.

A trusted local module without `get_plugin()` can supply legacy `connect(**options)` and `harvest(machine, device, **kwargs)` functions and optionally `send_msg(device, content, **kwargs)`. The adapter passes the original device to these hooks. Legacy options are forwarded as keyword arguments and checked by the module at connection time. Existing `connect -m FILE` and REPL-specific `CMD_SETS` remain available through the legacy module workflow.

## Proposed standalone workspace commands

```yaml
commands:
  check:
    run: validate
    args: ["machine.smal"]
  flash:
    path: extensions/flash.py
```

Each command entry defines exactly one of two forms.

- **Predefined invocation.** `run` names a registered bundled or plugin command. Optional `args` is a list of literal string tokens. Resolve declared file arguments relative to the workspace root. Pass tokens directly to the target parser without shell expansion. Version 1 proposes fixed arguments and disallows chaining predefined invocations. Return the target's result and exit status.
- **Executable extension.** `path` identifies a Python module providing the named command. It uses the shared command contract. The Python export interface belongs to the plugin implementation.

Load trusted providers before resolving predefined invocations. Trust comes from user-local decisions. A manifest cannot grant itself permission to import code or install packages. Activation registers commands without invoking them.

An untrusted module, missing target, conflicting command name, or invalid contribution produces a warning naming the entry and cause. Keep previously registered commands and continue processing independent contributions. Send one-shot warnings to stderr. Invoking an unavailable command fails.

## Turnstile acceptance example

From the [examples directory](../examples/), activating the example workspace should discover `machine.smal` and select it as the initial machine. Running `smal --format json check` should produce the same response as `smal --format json validate machine.smal` in that workspace. Both enforce every rule and skip corrections. Running `smal --no-workspace validate machine.smal` should perform the standalone schema check.
