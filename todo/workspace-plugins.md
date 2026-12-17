# Workspace plugin design

The [core contract](../src/smal/plugins/contract.py) and [plugin registry](../src/smal/plugins/registry.py) are implemented. Local and installed [plugin discovery](../docs/workspace-manifest.md#plugin-discovery) is available. The [device protocols](../src/smal/plugins/capabilities/device.py) are implemented. The REPL supports [workspace targets](../docs/workspace-manifest.md#device-targets).

## Authoring a plugin

Export a zero-argument `get_plugin` function matching `smal.plugins.PluginFactory`. This example wraps SMAL's existing validation command to illustrate a command-only provider.

```python
from smal.plugins import Plugin, PluginMetadata
from smal.plugins.bundled.state_machines.validate import VALIDATE


def get_plugin() -> Plugin:
    return Plugin(
        metadata=PluginMetadata(
            id="state_machines",
            name="State machines",
            version="1.0.0",
            api_version=1,
        ),
        commands=(VALIDATE,),
    )
```

Declare the API version the plugin was written against as a literal. The host exposes `PLUGIN_API_VERSION` for compatibility checks. The provider's own release version follows PEP 440. Each command's `provider` must match the stable metadata ID.

The frozen descriptor accepts tuples of commands, capabilities, or both. Each capability exposes a nonempty `capability_id` identifying its contract. A provider can contribute at most one implementation per capability ID. The base protocol checks identity only. Specialized APIs will define the operations required for each capability. Construction checks conflicts within a provider. The registry handles conflicts across providers.

## Registering providers

Each runtime has a plugin registry bound to its command registry. `Runtime()` starts empty. `create_runtime()` registers the bundled state machines plugin through its factory.

```python
from smal.core.context import Runtime
from smal.plugins.bundled.state_machines import get_plugin

runtime = Runtime()
plugin = get_plugin()
runtime.plugins.register(plugin, alias="machines")
assert runtime.plugins.resolve("machines") is plugin
assert runtime.commands.resolve("validate") is plugin.commands[0]
```

Register descriptors before building frontend commands. Provider IDs and workspace aliases share a namespace. A conflicting provider ID, alias, command, or command alias raises `ValueError` and leaves both registries unchanged. The caller decides how to report a rejected plugin and whether to continue loading others.

Use `runtime.plugins.plugins()` to list providers once each, or `runtime.plugins.providers("device")` to filter by capability. Use `runtime.plugins.capability("board", "device")` to request one implementation. A missing provider or capability returns `None`.

## What a plugin provides

A plugin is a versioned provider of one or more capabilities. SMAL owns the contracts and the commands that use them. A plugin can also contribute commands for operations specific to its hardware or domain.

For example, a serial board and a simulator can both support `connect`, `disconnect`, and messaging. Only the simulator might support resetting simulated time. The shared commands work with either provider. The simulator can publish a separate command for its clock.

Keep three concepts distinct.

| Object | Example | Owner |
| --- | --- | --- |
| Plugin | A Python package or local module implementing a board driver | Plugin author |
| Target | A named configuration such as `bench` or `spare` using that driver | Workspace |
| Connection | An open serial port for `bench` | Runtime session |

## Workspace declaration

```yaml
plugins:
  board:
    path: extensions/board.py

targets:
  bench:
    plugin: board
    options:
      port: /dev/ttyUSB0
      baudrate: 115200
  spare:
    plugin: board
    options:
      port: /dev/ttyUSB1
      baudrate: 115200
```

The manifest supports both local and installed providers. Use `targets` as a mapping of names to provider references and options. The plugin supplies a Pydantic model for its options. Validate each target separately so a typo in `spare` leaves `bench` usable. Keep credentials outside the manifest.

Use `entry_point: acme.board` in place of `path`. Resolve it from the Python environment's `smal.plugins` entry point group. Require exactly one matching provider. Installation remains a separate operation.

## Discovery and activation

1. Check workspace compatibility. Register bundled providers explicitly. Enumerate only the workspace's declared external providers. Do not scan arbitrary Python files.
2. Resolve local paths within the workspace root, including symlink checks. Check user-local trust before importing a file or loading an entry point. A workspace declaration cannot grant trust. In-process Python plugins run with the user's privileges.
3. Load each approved provider once per runtime. For a local file, call its exported `get_plugin()` factory. For a package, the entry point resolves to the same kind of factory. The factory returns a descriptor containing a stable ID, plugin version, core API version, and optional driver and command contributions. Loading must not open hardware.
4. Validate the descriptor, API compatibility, and all command names and aliases before registering any part of that provider. Reject collisions without replacing an existing provider. The workspace key is a local alias for the plugin ID.
5. Validate targets and resolve predefined invocations against successfully registered providers. Record failures with their source and cause. Keep independent contributions active and send one-shot warnings to stderr. An explicitly requested unavailable provider must fail without falling back to another device.

A plugin's release version, the plugin API version, and the workspace's supported SMAL versions have different purposes. Start with integer API version 1 and require an exact API match. Metadata returned by Python is available only after import and cannot authorize that import.

## Device API

Import the public protocols and helpers from `smal.plugins`. The interfaces are structural. Drivers and connections can implement the methods directly without inheriting the protocols.

| Interface | Required members |
| --- | --- |
| `DeviceDriver[Options]` | `capability_id = DEVICE_CAPABILITY`, `options_model = Options`, and `connect(options)` |
| `ConnectedDevice` | `get_name()`, `get_connection_details()`, and `disconnect(**kwargs)` |
| `MessagingDevice` | A connected device with `send(content, **kwargs)` accepting text, bytes, or a dictionary and returning a message or `None` |
| `DebugDevice` | A connected device with `harvest(machine, **kwargs)` returning serialized SMAL debug records as bytes or a bytearray |

Return the driver in the plugin's `capabilities` tuple. Registration checks the driver and its Pydantic options model without opening hardware. The driver owns cleanup if opening fails. On success the caller owns the connection and must handle a false return from `disconnect()`.

For example, given a registered driver with the workspace alias `board`, a caller can open a session explicitly.

```python
from smal.plugins import DebugDevice, MessagingDevice, connect_device

driver = runtime.plugins.device_driver("board")
if driver is None:
    raise LookupError("No device driver registered for board")

device = connect_device(driver, {"port": "/dev/ttyUSB0", "baudrate": 115200})
try:
    if isinstance(device, MessagingDevice):
        reply = device.send("status")
    if isinstance(device, DebugDevice):
        records = device.harvest("Turnstile")
finally:
    if not device.disconnect():
        print("Device reported a disconnect failure")
```

The driver defines its own option names and types. `connect_device` runs Pydantic validation before calling the driver. A connection can implement either optional protocol, both, or neither. See the [simulated driver tests](../src/smal/tests/test_device.py) for complete examples.

The [legacy adapter](../src/smal/repl/legacy_driver.py) wraps the current `ConnectedDevice` and delegates to the legacy module's `send_msg(device, content)` and `harvest(name, device)` functions. Existing target modules require `harvest`. New providers may omit it. Keep legacy `CMD_SETS` in the REPL adapter during migration. New commands use the shared `Command` contract.

## Session behavior

- Discovery inventories providers and configured targets. Hardware enumeration, if supported, is a separate explicit operation.
- In the REPL, `connect bench` opens a connection that subsequent commands reuse. Start with one active connection per runtime. Require explicit disconnect before switching targets. Close on session exit and before workspace replacement.
- A one-shot device operation takes an explicit target, opens it for that invocation, and closes it in a `finally` block. A standalone CLI `connect` cannot establish state for a later process.
- A future `plugins list` should show provider source, ID, capabilities, and reasons for skipped or failed loads without retrying imports.

## First implementation slice

- [x] Define the plugin descriptor, metadata, factory, and base capability protocol.
- [x] Register providers and their commands together per runtime.
- [x] Define device protocols.
- [x] Adapt one legacy target and implement an in-memory loopback driver. Exercise the same command against both.
- [x] Add local provider discovery, per-invocation trust checks, and isolated registration before frontend dispatch.
- [x] Add manifest targets.
- [x] Test two targets sharing a provider, one invalid target, an untrusted file with an import side effect, an API mismatch, and a command collision. Verify no connection opens during activation.
- [x] Verify REPL connection reuse, unsupported operations, and one-shot cleanup on success and failure.
- [x] Add installed entry points in the `smal.plugins` group.
