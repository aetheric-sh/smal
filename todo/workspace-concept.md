# What is a SMAL workspace?

This document defines the intended workspace behavior for both the CLI and REPL. See the [proposed manifest format](../docs/workspace-manifest.md) and the [CLI and REPL roadmap](cli-workspaces.md#3-load-workspace-configuration).

## Definition

A **workspace** is a directory that defines a shared project context for SMAL commands. A single `*.smalws` manifest identifies the directory as the workspace root and describes the project's resources, capabilities, and defaults. The CLI and REPL use the same context.

A **machine** describes how a system behaves. A **workspace** describes how people work on a project. A **session** holds the choices and live objects used while commands run. Many sessions can use the same workspace independently.

## Why use one?

Consider the [turnstile example](../examples/machine.smal). Anyone can validate that file directly. As the project grows, the team might add a second machine for a card reader, a custom firmware template, and a command to check both machines. A workspace gives those resources a common point of reference. A teammate opening the project can identify the intended inputs, see which extensions provide the project commands, and use the same defaults as the build job.

The workspace remains optional. A standalone file still works with `smal validate machine.smal`. Creating a workspace should become useful when there is project knowledge worth sharing.

## What belongs in the workspace?

| Shared information | Example from the turnstile project |
| --- | --- |
| Identity and purpose | A name and a short description of the access control project |
| Compatibility | The SMAL versions the team supports |
| Project resources | The turnstile and reader definitions, scripts, and firmware templates |
| Validation policy | Rules and corrections the project enforces or disables |
| Commands | Predefined invocations and executable extensions |
| Defaults | A preferred output format and an initial machine for interactive work |

Machine definitions, scripts, and templates remain ordinary files in their own formats. Paths declared in the manifest are relative to the workspace root. SMAL automatically discovers resources defined in the workspace during activation. Users can then reference them without a separate registration step. Discovering a machine leaves the choice of active machine to the workspace defaults and session.

The core runtime understands workspace identity, compatibility, and contributions. Plugins interpret their own resources and settings. For example, the state machines plugin understands an initial machine. A workspace can have zero, one, or several machines.

## What stays outside the shared definition?

| Owner | Examples | Lifetime |
| --- | --- | --- |
| Individual user | History, personal aliases, trust decisions, remembered machine selection | Local to the user, with project-specific choices kept separate across workspaces |
| Running session | Loaded models, active machine, live device connection, command registry | One CLI invocation or REPL session |
| Local environment | Installed plugin code, credentials, device access | Managed separately on each system |

Selecting a different machine in the REPL should leave the shared default unchanged. A developer can resume work on the reader while a teammate starts with the turnstile. A one-shot command should use explicit inputs and project defaults without silently inheriting yesterday's interactive selection.

Existing SMAL persistence also stores rules, corrections, cached machines, scripts, and module paths. Introducing a workspace should leave those records intact.

## Activating a workspace

1. **Check compatibility first.** If the running SMAL version falls outside the workspace's supported range, activation fails. Identify the workspace, running version, and required range. Leave the workspace inactive and apply none of its settings or contributions.
2. **Discover resources.** Make workspace-defined machines, scripts, templates, and other recognized resources available to their plugins. Discovery alone grants no permission to execute code, install dependencies, or connect to devices.
3. **Apply project policy.** The workspace can enforce or disable validation rules and corrections. Explicit project settings take precedence over personal settings while the workspace is active. They leave the user's stored preferences unchanged.
4. **Register project commands.** A predefined invocation gives a name to an existing command and its arguments. An executable extension supplies new behavior and must satisfy the user's trust settings before loading. Both forms are available through the CLI and REPL.

For example, an incompatible installation might report the following error.

> Cannot activate workspace 'Access Control'. Running SMAL 0.6.6. This workspace requires SMAL >=0.7.0 and <0.8.0.

## When a contribution fails

Once compatibility is established, load contributions independently. If an extension is missing, invalid, or untrusted, warn the user and identify the affected contribution. Independent commands remain available. Running an unavailable command fails.

For example, a missing firmware extension should leave the bundled validator available. If a project command promises to check both the turnstile and the reader, it must still fail when the reader definition is missing.
