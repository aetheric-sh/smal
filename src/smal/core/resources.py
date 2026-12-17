"""Workspace resource inventory, scoped to one runtime."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, get_args

import yaml

if TYPE_CHECKING:
    from smal.core.workspace import Resources

ResourceKind = Literal["machines", "scripts", "templates"]
RESOURCE_KINDS: tuple[ResourceKind, ...] = get_args(ResourceKind)


def _expand(root: Path, kind: ResourceKind, patterns: list[str], warnings: list[str]) -> dict[str, Path]:
    files = {}
    for pattern in patterns:
        matched = False
        try:
            for path in root.glob(pattern):
                if not path.is_file():
                    continue
                matched = True
                resolved = path.resolve(strict=True)
                if not resolved.is_relative_to(root):
                    warnings.append(f"Skipping {kind} resource {path.relative_to(root)} outside workspace {root}")
                    continue
                files[path.relative_to(root).as_posix()] = resolved
        except (OSError, RuntimeError, ValueError) as exc:
            warnings.append(f"Cannot discover {kind} matching {pattern!r}: {exc}")
            continue
        if not matched:
            warnings.append(f"No {kind} matched {pattern!r} in {root}")
    return dict(sorted(files.items()))


@dataclass
class ResourceIndex:
    """Map workspace-relative identifiers to resolved file paths."""

    machines: dict[str, Path] = field(default_factory=dict)
    scripts: dict[str, Path] = field(default_factory=dict)
    templates: dict[str, Path] = field(default_factory=dict)

    @classmethod
    def discover(cls, root: Path, declarations: Resources, warnings: list[str]) -> ResourceIndex:
        """Expand only declared paths and globs without loading or executing files."""
        root = root.resolve()
        return cls(**{kind: _expand(root, kind, getattr(declarations, kind), warnings) for kind in RESOURCE_KINDS})

    def resolve_input(self, path: Path, *kinds: ResourceKind) -> Path:
        """Prefer explicit filesystem inputs, then look up a workspace identifier."""
        if path.is_absolute() or path.exists():
            return path
        for kind in kinds:
            match = getattr(self, kind).get(path.as_posix())
            if match is not None:
                return match
        return path

    def machine_path(self, selection: str) -> Path | None:
        """Resolve a resource ID or an unambiguous machine name on demand."""
        direct = self.machines.get(Path(selection).as_posix())
        if direct is not None:
            return direct
        matches = set()
        for path in self.machines.values():
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, yaml.YAMLError):
                continue
            if isinstance(data, dict) and data.get("machine") == selection:
                matches.add(path)
        if len(matches) > 1:
            raise ValueError(f"Ambiguous machine {selection!r}. Specify its workspace path.")
        return next(iter(matches), None)
