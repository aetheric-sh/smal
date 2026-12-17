"""Resolve declared workspace providers and load explicitly trusted factories."""

from __future__ import annotations

import sys
from contextlib import redirect_stdout
from dataclasses import dataclass
from importlib import metadata, util
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from smal.core.workspace import Extension, InstalledPlugin
from smal.plugins.contract import Plugin
from smal.plugins.legacy import legacy_plugin

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from smal.core.workspace import Workspace
    from smal.plugins.registry import PluginRegistry


@dataclass(frozen=True)
class Candidate:
    """A provider source resolved without importing its Python code."""

    alias: str
    source: Path | metadata.EntryPoint


def _resolve(root: Path, declaration: Extension | InstalledPlugin) -> Path | metadata.EntryPoint:
    if isinstance(declaration, InstalledPlugin):
        matches = list(metadata.entry_points(group="smal.plugins", name=declaration.entry_point))
        if len(matches) != 1:
            raise ValueError(f"Expected one smal.plugins entry point named {declaration.entry_point!r}, found {len(matches)}")
        return matches[0]
    path = (root / declaration.path).resolve(strict=True)
    if not path.is_relative_to(root) or path.suffix != ".py" or not path.is_file():
        raise ValueError(f"Expected a Python file inside {root}, got {path}")
    return path


def discover_plugins(workspace: Workspace, root: Path, warnings: list[str]) -> Iterator[Candidate]:
    """Enumerate declared sources once, reporting resolution errors independently."""
    root = root.resolve()
    seen: dict[Path | metadata.EntryPoint, str] = {}
    for alias, declaration in workspace.plugins.items():
        try:
            source = _resolve(root, declaration)
        except Exception as exc:  # noqa: BLE001 - A broken provider must not disable its peers.
            warnings.append(f"Plugin {alias!r} ({declaration}): {exc}")
            continue
        if source in seen:
            warnings.append(f"Plugin {alias!r} duplicates the source of {seen[source]!r}")
            continue
        seen[source] = alias
        yield Candidate(alias, source)


def _publish(plugin: Plugin, registry: PluginRegistry, alias: str) -> None:
    """Reject frontend conflicts before publishing commands to either frontend."""
    if not isinstance(plugin, Plugin):
        raise TypeError("get_plugin() must return a Plugin")
    if plugin.commands:
        from cmd2.parsing import StatementParser

        from smal.repl.repl_main import SMALREPL

        parser = StatementParser()
        for command in plugin.commands:
            for name in (command.name, *command.aliases):
                if name == "repl" or any(hasattr(cls, f"do_{name}") for cls in (SMALREPL, *SMALREPL.BUILTIN_COMMAND_SETS)):
                    raise ValueError(f"Command {name!r} conflicts with a built-in command")
                if name.startswith("-") or not parser.is_valid_command(name)[0]:
                    raise ValueError(f"Invalid command name {name!r}")
    registry.register(plugin, alias=alias)


def _load_file(path: Path, registry: PluginRegistry, alias: str) -> None:
    name = f"_smal_plugin_{uuid4().hex}"
    spec = util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot import {path}")
    module = util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
        plugin = module.get_plugin() if hasattr(module, "get_plugin") else legacy_plugin(module, alias)
        _publish(plugin, registry, alias)
    except BaseException:
        sys.modules.pop(name, None)
        raise


def _register(candidate: Candidate, registry: PluginRegistry, files: frozenset[Path], entries: frozenset[str]) -> None:
    source = candidate.source
    if registry.resolve(candidate.alias) is not None:
        raise ValueError(f"Plugin name {candidate.alias!r} is already registered")
    if isinstance(source, Path):
        if source not in files:
            raise PermissionError(f"Untrusted file. Review it before using --trust-plugin {source}")
        _load_file(source, registry, candidate.alias)
    else:
        if source.name not in entries:
            raise PermissionError(f"Untrusted entry point. Review it before using --trust-entry-point {source.name}")
        _publish(source.load()(), registry, candidate.alias)


def load_plugins(
    candidates: Iterable[Candidate],
    registry: PluginRegistry,
    warnings: list[str],
    *,
    trusted_files: frozenset[Path] = frozenset(),
    trusted_entry_points: frozenset[str] = frozenset(),
) -> set[str]:
    """Return only successfully loaded workspace aliases so targets cannot bind by accident."""
    loaded: set[str] = set()
    for candidate in candidates:
        try:
            with redirect_stdout(sys.stderr):
                _register(candidate, registry, trusted_files, trusted_entry_points)
            loaded.add(candidate.alias)
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - Contain provider import and factory failures.
            warnings.append(f"Plugin {candidate.alias!r} ({candidate.source}): {type(exc).__name__}: {exc}")
    return loaded
