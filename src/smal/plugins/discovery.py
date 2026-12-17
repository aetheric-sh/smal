"""Resolve declared workspace providers and load explicitly trusted factories."""

from __future__ import annotations

import sys
from contextlib import contextmanager, redirect_stdout
from dataclasses import dataclass
from importlib import metadata, util
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from smal.core.trust import TrustStore, resolve_entry
from smal.core.workspace import Extension, InstalledPlugin
from smal.plugins.contract import Plugin
from smal.repl.legacy_driver import legacy_plugin

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from types import ModuleType

    from smal.core.workspace import Workspace
    from smal.plugins.registry import PluginRegistry


@dataclass(frozen=True)
class Candidate:
    """A provider source resolved without importing its Python code."""

    alias: str
    source: Path | metadata.EntryPoint


def _resolve(root: Path, declaration: Extension | InstalledPlugin) -> Path | metadata.EntryPoint:
    if isinstance(declaration, InstalledPlugin):
        return resolve_entry(declaration.entry_point)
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
    for command in plugin.commands:
        for name in (command.name, *command.aliases):
            check_command_name(name)
    registry.register(plugin, alias=alias)


def check_command_name(name: str) -> None:
    """Reserve frontend commands and require valid REPL tokens."""
    from cmd2.parsing import StatementParser

    from smal.repl.repl_main import SMALREPL

    if name == "repl" or any(hasattr(cls, f"do_{name}") for cls in (SMALREPL, *SMALREPL.BUILTIN_COMMAND_SETS)):
        raise ValueError(f"Command {name!r} conflicts with a built-in command")
    if name.startswith("-") or not StatementParser().is_valid_command(name)[0]:
        raise ValueError(f"Invalid command name {name!r}")


@contextmanager
def load_module(path: Path, content: bytes) -> Iterator[ModuleType]:
    """Execute exactly the reviewed bytes, bypassing stale bytecode caches."""
    name = f"_smal_plugin_{uuid4().hex}"
    spec = util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot import {path}")
    module = util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        exec(compile(content, str(path), "exec"), module.__dict__)  # noqa: S102
        yield module
    except BaseException:
        sys.modules.pop(name, None)
        raise


def _register(candidate: Candidate, registry: PluginRegistry, files: frozenset[Path], entries: frozenset[str], store: TrustStore, approved: set[str]) -> None:
    source = candidate.source
    if registry.resolve(candidate.alias) is not None:
        raise ValueError(f"Plugin name {candidate.alias!r} is already registered")
    if isinstance(source, Path):
        content = store.reviewed_bytes(source, files)
        approved.add(candidate.alias)
        with load_module(source, content) as module:
            plugin = module.get_plugin() if hasattr(module, "get_plugin") else legacy_plugin(module, candidate.alias)
            _publish(plugin, registry, candidate.alias)
    else:
        store.check_entry(source, entries)
        approved.add(candidate.alias)
        _publish(source.load()(), registry, candidate.alias)


def load_plugins(
    candidates: Iterable[Candidate],
    registry: PluginRegistry,
    warnings: list[str],
    *,
    store: TrustStore | None = None,
    approved: set[str] | None = None,
    trusted_files: frozenset[Path] = frozenset(),
    trusted_entry_points: frozenset[str] = frozenset(),
) -> set[str]:
    """Return only successfully loaded workspace aliases so targets cannot bind by accident."""
    loaded: set[str] = set()
    if approved is None:
        approved = set()
    store = store or TrustStore()
    for candidate in candidates:
        try:
            with redirect_stdout(sys.stderr):
                _register(candidate, registry, trusted_files, trusted_entry_points, store, approved)
            loaded.add(candidate.alias)
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - Contain provider import and factory failures.
            warnings.append(f"Plugin {candidate.alias!r} ({candidate.source}): {type(exc).__name__}: {exc}")
    return loaded
