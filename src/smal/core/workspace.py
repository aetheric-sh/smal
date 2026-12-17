"""Typed SMAL workspace manifests and safe YAML serialization."""

from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath
from typing import Annotated, Any, ClassVar, Literal

import yaml
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import Version
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue, StrictInt, StringConstraints, TypeAdapter, ValidationError, field_validator

from smal.utilities.corrections import ALL_CORRECTIONS
from smal.utilities.rules import ALL_RULES


class _ManifestLoader(yaml.SafeLoader):
    """Reject duplicate keys before YAML can silently overwrite settings."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[str, Any]:
        """Require unique string keys at every level."""
        keys = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node)
            if not isinstance(key, str) or key in keys:
                raise yaml.constructor.ConstructorError(None, None, f"Expected a unique string key, got {key!r}", key_node.start_mark)
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


def _relative(value: str) -> str:
    path = PureWindowsPath(value)
    if path.anchor or ".." in path.parts or not path.parts or "\x00" in value:
        raise ValueError("Expected a relative path within the workspace")
    return value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ResourcePath = Annotated[Name, AfterValidator(_relative)]
Policy = Literal["enforce", "disable", "inherit"]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, validate_by_name=True)


class Resources(_Section):
    """Workspace-relative paths or glob patterns grouped by resource type."""

    machines: list[ResourcePath] = Field(default_factory=list)
    scripts: list[ResourcePath] = Field(default_factory=list)
    templates: list[ResourcePath] = Field(default_factory=list)


class ValidationPolicy(_Section):
    """Group policy with exceptions for individual checks."""

    default: Policy = "inherit"
    overrides: dict[Name, Policy] = Field(default_factory=dict)

    _known_names: ClassVar[frozenset[str] | None] = None

    @field_validator("overrides")
    @classmethod
    def _known_checks(cls, value: dict[str, Policy]) -> dict[str, Policy]:
        if cls._known_names is not None:
            unknown = value.keys() - cls._known_names
            if unknown:
                raise ValueError(f"Unknown {cls.__name__} overrides: {', '.join(sorted(unknown))}")
        return value

    def resolve(self, name: str) -> Policy:
        """Return the effective workspace policy for a named check."""
        return self.overrides.get(name, self.default)


class RulePolicy(ValidationPolicy):
    """Allow overrides for registered machine rules."""

    _known_names = frozenset(rule.name for rule in ALL_RULES)


class CorrectionPolicy(ValidationPolicy):
    """Allow overrides for registered machine corrections."""

    _known_names = frozenset(correction.name for correction in ALL_CORRECTIONS)


class Settings(_Section):
    """Workspace defaults and machine validation policies."""

    format: Literal["text", "json"] = "text"
    machine: ResourcePath | None = None
    rules: RulePolicy = Field(default_factory=RulePolicy)
    corrections: CorrectionPolicy = Field(default_factory=CorrectionPolicy)


class Extension(_Section):
    """Reference to a Python provider, without importing it."""

    path: ResourcePath


class InstalledPlugin(_Section):
    """An installed factory in the smal.plugins entry point group."""

    entry_point: Name


class Target(_Section):
    """Named connection configuration for a workspace device provider."""

    plugin: Name
    options: dict[str, JsonValue] = Field(default_factory=dict)


class Invocation(_Section):
    """Predefined command with literal argument tokens."""

    run: Name
    args: list[str] = Field(default_factory=list)


def _smal_specifiers(value: str) -> SpecifierSet:
    """Accept PEP 440, bare pins and the original space-separated comparisons."""
    if value[0].isdigit() or value.startswith(("v", "V")):
        return SpecifierSet(f"=={Version(value)}")

    # Preserve whitespace between an operator and its version.
    spec = re.sub(r"(?<=[^,\s])\s+(?=[<>=!~])", ",", value)
    if any(not part.strip() or part.strip() == "===" for part in spec.split(",")):
        raise ValueError("Empty SMAL version comparison")
    try:
        return SpecifierSet(spec)
    except InvalidSpecifier as exc:
        raise ValueError(f"Invalid SMAL version requirement {value!r}: {exc}") from exc


class Workspace(_Section):
    """Version 1 workspace manifest, independent of activation and local state."""

    schema_version: Annotated[StrictInt, Field(ge=1, le=1)] = Field(alias="schema")
    name: Name
    description: str | None = None
    supported_smal_version: Name
    resources: Resources = Field(default_factory=Resources)
    settings: Settings = Field(default_factory=Settings)
    plugins: dict[Name, Extension | InstalledPlugin] = Field(default_factory=dict)
    targets: dict[Name, Target] = Field(default_factory=dict)
    commands: dict[Name, Invocation | Extension] = Field(default_factory=dict)

    @field_validator("supported_smal_version")
    @classmethod
    def _version_range(cls, value: str) -> str:
        _smal_specifiers(value)
        return value

    def supports_smal_version(self, version: str) -> bool:
        """Check a single SMAL release, requiring explicit opt-in to prereleases."""
        spec = _smal_specifiers(self.supported_smal_version)
        return spec.contains(Version(version), prereleases=bool(spec.prereleases))

    @classmethod
    def read_for_startup(cls, path: Path) -> tuple[Workspace, list[str]]:
        """Isolate malformed plugin, target and command declarations while keeping core settings strict."""
        try:
            data = yaml.load(path.read_text(encoding="utf-8"), Loader=_ManifestLoader)  # noqa: S506 - SafeLoader subclass
            warnings = []
            sections = (
                ("plugins", TypeAdapter(dict[Name, Extension | InstalledPlugin])),
                ("targets", TypeAdapter(dict[Name, Target])),
                ("commands", TypeAdapter(dict[Name, Invocation | Extension])),
            )
            for section, adapter in sections:
                if not isinstance(data, dict) or not isinstance(data.get(section), dict):
                    continue
                kind = section[:-1].capitalize()
                valid = {}
                for alias, declaration in data[section].items():
                    try:
                        entry = adapter.validate_python({alias: declaration})
                    except ValidationError as exc:
                        warnings.append(f"{kind} {alias!r}: {exc}")
                        continue
                    if valid.keys() & entry.keys():
                        warnings.append(f"Duplicate {kind} alias {alias!r}")
                        continue
                    valid.update(entry)
                data[section] = valid
            return cls.model_validate(data, by_alias=True, by_name=False), warnings
        except (ValueError, yaml.YAMLError) as exc:
            raise ValueError(f"{path}: {exc}") from exc

    @classmethod
    def from_yaml(cls, text: str) -> Workspace:
        """Parse a single YAML manifest without activating it."""
        data = yaml.load(text, Loader=_ManifestLoader)  # noqa: S506 - SafeLoader with duplicate key detection
        return cls.model_validate(data, by_alias=True, by_name=False)

    def to_yaml(self) -> str:
        """Serialize the manifest using public YAML field names."""
        data = self.model_dump(mode="json", by_alias=True, exclude_none=True, exclude_defaults=True)
        # In-place edits to lists and mappings bypass assignment validation.
        self.model_validate(data)
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)

    @classmethod
    def from_file(cls, path: str | Path) -> Workspace:
        """Read a UTF-8 manifest and include the source path in parse errors."""
        source = Path(path)
        try:
            return cls.from_yaml(source.read_text(encoding="utf-8"))
        except (ValueError, yaml.YAMLError) as exc:
            raise ValueError(f"{source}: {exc}") from exc

    def to_file(self, path: str | Path) -> None:
        """Write a UTF-8 YAML manifest."""
        Path(path).write_text(self.to_yaml(), encoding="utf-8")


def find_workspace(selection: Path | None = None) -> Path | None:
    """Select a manifest explicitly or locate the nearest enclosing workspace."""
    if selection is not None:
        if selection.is_file() and selection.suffix == ".smalws":
            return selection.resolve()
        if not selection.is_dir():
            raise ValueError(f"Expected a workspace directory or .smalws file: {selection}")
    cwd = Path.cwd()
    for directory in (selection,) if selection is not None else (cwd, *cwd.parents):
        manifests = sorted(path for path in directory.glob("*.smalws") if path.is_file())
        if len(manifests) > 1:
            raise ValueError(f"Multiple workspaces in {directory}: {', '.join(p.name for p in manifests)}. Select a file with --workspace.")
        if manifests:
            return manifests[0].resolve()
    if selection is not None:
        raise ValueError(f"No .smalws file in {selection}")
    return None
