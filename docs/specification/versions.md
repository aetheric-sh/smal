# Language versions and compatibility

[Specification index](README.md) · Phase 1 draft

Select a language version, migrate files and check workspace, plugin and runtime compatibility.

## Version identity and declaration

New machine definitions MUST declare their language version as a string in the top-level `smal` mapping. The language version identifies the syntax, type system and execution semantics together. The top-level `version` remains the developer-assigned revision of the machine.

The following header illustrates the two independent identifiers.

```yaml
smal:
  language_version: "1.0.0"

machine: Turnstile
version: 2.3.1
```

A tooling release MAY support multiple language versions, and multiple tooling releases MAY implement the same language version. Workspace schema and tooling compatibility requirements are independent of the machine’s language declaration. Neither the workspace nor the loader may silently override or upgrade the declared semantics.

## Language version numbering

Language releases follow Semantic Versioning. A declaration MUST identify a specific version with all three numeric components, `MAJOR.MINOR.PATCH`. Each component is a nonnegative decimal integer without leading zeros. Compare components numerically from left to right. Version ranges and abbreviated versions are invalid.

### Experimental releases before 1.0

Any language release with major version zero MAY change syntax or observable behavior, add features or remove them without prior deprecation. This includes patch releases. For example, `0.1.1` may reject a machine valid under `0.1.0`.

The [exact-version loading rules](#backward-compatibility-across-language-generations) still apply. A tool supporting both versions must interpret a machine declaring `0.1.0` using that version’s rules. If it supports only `0.1.1`, normal loading must fail. Changing the declaration requires [explicit migration](#assisted-migration).

### Prerelease identifiers

A machine may declare an exact prerelease such as `1.0.0-beta.2`. Follow [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html) for syntax and precedence. After the numeric core, use a hyphen followed by one or more dot-separated identifiers. Each identifier contains only ASCII letters, digits and hyphens. Empty identifiers and leading zeros in purely numeric identifiers are invalid.

Compare numeric cores first. For equal cores, every prerelease precedes the release without a prerelease suffix. Compare identifiers left to right. Numeric identifiers compare numerically and precede nonnumeric ones. Compare other identifiers in case-sensitive ASCII order. When one list is a prefix of the other, the shorter list comes first.

Each prerelease is a distinct language version. Breaking changes are permitted between prereleases. Tooling MUST explicitly support the declared prerelease even when it supports the corresponding stable release or a workspace permits the version. Moving to a stable release requires [explicit migration](#assisted-migration).

### Stable releases

For stable releases beginning with `1.0.0`, apply the highest increment required by any change in the release. Reset less significant components to zero. Adding a [reserved identifier](format.md#reserved-identifiers) that invalidates a previously valid definition requires a major release.

| Increment | Required change | Example |
|---|---|---|
| Major | A change invalidates a previously valid machine or changes its specified observable behavior. | Change transition precedence. |
| Minor | A backward-compatible addition or deprecation preserves existing valid machines and their specified behavior. | Add a built-in without changing existing name resolution. |
| Patch | A correction or clarification preserves existing syntax and specified behavior without adding features. | Correct a specification example to match an existing rule. |

A tooling fix that restores conformance to an unchanged specification does not require a language release.

## Backward compatibility across language generations

Each tooling release MUST declare the language versions it supports. The supported set MAY span multiple major versions. A shared major version alone does not establish tooling support.

For a machine with a language declaration, tools MUST select the declared version before interpreting version-dependent constructs. Validation, simulation, verification and code generation MUST preserve that version’s syntax, type rules and observable behavior. Versions MAY share an implementation when it preserves these requirements. Generated artifacts MUST record the language version used.

For normal loading, if the declared version is unsupported, the tool MUST reject the operation and report the requested version and supported versions. It MUST NOT substitute a default or nearby version. Changing the declared language version requires explicit migration.

## Unversioned machine definitions

Normal loading MUST reject a machine definition that omits `smal.language_version`. The diagnostic MUST identify the missing field and direct the user to explicit migration. Tools MUST NOT infer a language version from the machine revision, workspace or installed tooling, or select a legacy execution mode.

An explicit migration operation MAY inspect an unversioned definition to identify required changes and produce a versioned definition. The result MUST declare its target language version and pass validation under that version before migration can be reported as successful. Normal loading MUST leave the source file unchanged.

A malformed declaration is a validation error. A well-formed but unsupported version follows [Backward compatibility across language generations](versions.md#backward-compatibility-across-language-generations).

## Forward compatibility and extension points

After selecting a supported language version under [Backward compatibility across language generations](versions.md#backward-compatibility-across-language-generations), tools MUST reject unknown fields at every level of the language schema and any construct or operation unavailable in that version. Workspace policies MUST NOT disable these checks. Diagnostics MUST identify the offending field or construct and its location. When possible, suggest a recognized spelling or identify the version that introduced the feature.

Only explicitly declared extension points permit open-ended data.

| Field | Permitted content |
|---|---|
| `metadata` | Arbitrary declarative annotations with no effect on machine execution. |
| `extensions` | A mapping from provider-qualified names such as `acme.testing` to provider-specific declarative data. |

Tools may treat unknown extension data as opaque without loading its provider. [Serialization](format.md#machine-identity-and-documentation) must preserve that data. An unrecognized provider alone does not invalidate an otherwise valid definition. Extension data MUST NOT silently alter core execution semantics or bypass validation.

For example, `transitions[0].gaurds` MUST fail validation. A tool can suggest `guards`, but MUST NOT silently correct the spelling or execute the transition as unconditional.

## Feature deprecation and removal

For stable language releases, a feature MAY be deprecated in a minor release. Deprecation MUST preserve the feature’s specified behavior. Use of a deprecated feature remains valid under every language version that supports it.

Tools MUST report use of a feature deprecated in the declared language version as a warning. The diagnostic MUST identify the feature, its source location, the version that deprecated it and the recommended replacement or migration path. Include the planned removal version when known. The warning alone MUST NOT invalidate a machine.

For stable language releases, removal requires a subsequent major language release. Before removal from a stable language release, maintainers MUST announce the deprecation and publish migration guidance covering the replacement and any behavioral differences. Provide automated migration where feasible. Migration remains explicit under [Backward compatibility across language generations](versions.md#backward-compatibility-across-language-generations).

Removing a feature from a new language version does not retire tooling support for earlier versions. Tools that support those versions MUST continue to implement the feature as originally specified.

## Tooling support lifecycle

SMAL MUST publish a lifecycle status for each language generation. Each tooling release identifies the exact versions it supports under [Backward compatibility across language generations](versions.md#backward-compatibility-across-language-generations). Generations have no fixed retirement schedule.

| Status | Meaning |
|---|---|
| `experimental` | Available for development and evaluation. |
| `current` | Recommended for new projects. |
| `supported` | Fully supported for existing projects. |
| `deprecated` | Still supported. Tools MUST warn of planned retirement. |
| `retired` | Support has ended in current tooling. Normal loading MUST fail with a compatibility diagnostic. |

Before retirement, maintainers MUST deprecate the generation, announce retirement in advance and publish migration guidance. Once tooling reaches its first stable release, removing support requires a major **tooling** release. Publishing a new language generation does not automatically retire an earlier one.

Historical specifications MUST remain accessible. For each retired generation, SMAL MUST identify the last tooling release that supported it.

## Assisted migration

Migration requires an explicit target language version and supports forward migration only. Tools MAY compose documented migration steps. A migration reader MAY inspect an unversioned or retired source when a supported migration path exists. This does not authorize normal loading or execution. If no path exists, report the unsupported source and target without changing any files.

By default, migration MUST produce a read-only analysis. The report MUST identify the source and target, distinguish automatic transformations from decisions requiring manual review, and support JSON output. Automatic transformations MUST have defined semantics. Tools MUST NOT guess how to resolve ambiguous behavioral changes.

| Mode | Required behavior |
|---|---|
| Default | Report proposed changes without writing files. |
| `--diff` | Preview proposed edits without writing files. |
| `--output PATH` | Write the validated result to a separate file. |
| `--apply` | Atomically replace the source with the validated result. |

Before writing a migrated definition, the tool MUST resolve all required review items, preserve the machine revision, metadata and extension data, set the target language declaration and validate the result under that version. Failed or incomplete migration MUST leave the source unchanged.

### Legacy guards without expressions

For each legacy guard that lacks an expression, the migration report MUST identify the guard, propose a Boolean input and a corresponding [guard expression](transitions.md#named-guard-declarations), and mark the proposal for mandatory review. Preserve the guard name so existing references still resolve.

For example, the proposed migration for `IsDoorClosed` adds a required host observation.

```yaml
inputs:
  - name: is_door_closed
    type: bool

guards:
  - name: IsDoorClosed
    expr: inputs.is_door_closed
```

The developer MUST explicitly accept the proposed input and expression or supply an alternative Boolean expression. Flag name collisions for review. Never assume a matching name denotes the same observation. Add a proposed input only when accepted. The host must supply accepted inputs in every [required snapshot](data.md#complete-input-snapshots).

Unresolved proposals block both `--output` and `--apply`. Normal loading still rejects expressionless guards.

## Workspace language policy

A workspace MAY contain machines from multiple language generations. The optional `settings.language` mapping governs machine language versions independently of `supported_smal_version`, which constrains the installed tooling.

```yaml
settings:
  language:
    supported_versions: ">=1.2.0,<3.0.0"
    default_version: "2.0.0"
```

- `supported_versions` MAY restrict the language versions permitted for execution within the workspace. Omission adds no workspace restriction. Tooling support under [Backward compatibility across language generations](versions.md#backward-compatibility-across-language-generations) is still required.
- `default_version` MAY specify an exact language version for newly created machines. When a range is present, the default MUST satisfy it. Scaffolding MUST write the selected version into the new machine’s `smal.language_version` field.

Neither setting overrides an existing declaration or supplies a missing one. Unversioned definitions still require explicit migration under [Unversioned machine definitions](versions.md#unversioned-machine-definitions).

An incompatible machine MUST remain discoverable and MUST NOT execute within the workspace. Workspace validation MUST identify each incompatible machine and explain the mismatch. A machine-level incompatibility alone MUST NOT prevent workspace activation, even when the machine is the configured default. An incompatible tooling release still prevents activation.

## Plugin language compatibility

Plugin API compatibility and machine language compatibility are independent. A plugin MAY declare a supported language version range. Its capabilities and commands MAY narrow that range. An omitted declaration imposes no additional restriction.

Before invoking a machine-dependent operation, the host MUST check the machine’s declared language version against the intersection of tooling support, workspace policy and all applicable plugin, capability and command ranges. No contribution can widen an inherited range. Plugin inspection MUST expose declared and effective requirements.

If the check fails, the host MUST reject the operation before invoking its handler and return a structured diagnostic identifying the operation, declared language version and conflicting requirements. A language mismatch alone MUST NOT prevent plugin registration, workspace activation or use of machine-independent operations.

For example, a device plugin can connect and exchange messages even when its debugger cannot interpret the selected machine’s language version.

## Generated artifacts and shared project runtime

The generator MUST supply a compatible runtime alongside the project’s machine-specific artifacts. Machines share runtime code while retaining independent instance state. The runtime MUST include only the features required by the project’s machines and preserve each machine’s declared language semantics. If a single runtime cannot satisfy those requirements, generation MUST fail with a diagnostic identifying the conflict.

Each generated machine MUST record its machine revision, declared language version, generator version, required runtime API version and machine definition fingerprint. The fingerprint identifies the generation input for traceability. A matching fingerprint alone does not establish that deployed firmware behaves correctly.

The runtime API is versioned independently of the language and generator. Generated code MUST diagnose incompatible runtime interfaces at compile time wherever the target permits.

Identical inputs and configuration under the same generator version MUST produce reproducible artifacts. Building and running the generated firmware MUST require no installed SMAL development tools. Installing newer tools MUST NOT replace a project’s runtime or regenerate its artifacts. Both operations require explicit action.
