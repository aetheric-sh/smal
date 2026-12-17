"""Provider publication, lookup, and registration failure isolation."""

from dataclasses import replace
from typing import Never

import pytest
from pydantic import BaseModel

from smal.core.context import Runtime, create_runtime
from smal.core.command_registry import CommandRegistry
from smal.plugins import Plugin, PluginMetadata, PluginRegistry
from smal.plugins.bundled.state_machines.diagram import DIAGRAM
from smal.plugins.bundled.state_machines.validate import VALIDATE


class Options(BaseModel):
    """No options required for this test driver."""


class Driver:
    """Stand-in for a device capability."""

    capability_id = "device"
    options_model = Options

    def connect(self, options: Options) -> Never:
        """Fail if registration attempts to open a connection."""
        pytest.fail(f"Unexpected connection with {options}")


def provider(name: str) -> Plugin:
    """Create a distinct device provider."""
    return Plugin(metadata=PluginMetadata(id=name, name=name, version="1.0", api_version=1), capabilities=(Driver(),))


def test_runtime() -> None:
    """Only the configured runtime factory publishes the bundled plugin."""
    assert Runtime().plugins.plugins() == []
    runtime = create_runtime()
    plugin = runtime.plugins.resolve("state_machines")
    assert plugin is not None
    assert plugin.commands == (VALIDATE, DIAGRAM)
    assert runtime.commands.resolve("validate") is VALIDATE
    runtime.plugins.register(provider("test"))
    assert create_runtime().plugins.resolve("test") is None


def test_capabilities() -> None:
    """Two providers can implement the same capability without ambiguity."""
    registry = PluginRegistry(CommandRegistry())
    first, second = provider("serial"), provider("simulator")
    registry.register(first, alias="board")
    registry.register(second, alias="simulator")
    assert registry.resolve("board") is registry.resolve("serial") is first
    assert registry.plugins() == registry.providers("device") == [first, second]
    assert registry.capability("board", "device") is first.capabilities[0]
    assert registry.capability("simulator", "device") is second.capabilities[0]
    assert registry.capability("missing", "device") is None
    assert registry.capability("board", "missing") is None


@pytest.mark.parametrize(("name", "alias"), [("serial", None), ("board", None), ("other", "serial"), ("other", "board"), ("other", " ")])
def test_provider_conflict(name: str, alias: str | None) -> None:
    """Provider IDs and local aliases cannot shadow existing entries."""
    runtime = Runtime()
    original = provider("serial")
    runtime.plugins.register(original, alias="board")
    plugin = replace(provider(name), commands=(replace(VALIDATE, provider=name),))
    with pytest.raises(ValueError):
        runtime.plugins.register(plugin, alias=alias)
    assert runtime.plugins.plugins() == [original]
    assert runtime.plugins.resolve("board") is original
    assert runtime.commands.commands() == []


def test_command_conflict() -> None:
    """A late command alias conflict must leave both registries unchanged."""
    runtime = create_runtime()
    before = runtime.commands.commands()
    first = replace(VALIDATE, provider="serial", name="check", aliases=("c",))
    second = replace(first, name="inspect", aliases=("i", "validate"))
    with pytest.raises(ValueError, match=r"validate.*serial.*state_machines"):
        runtime.plugins.register(replace(provider("serial"), commands=(first, second)), alias="board")
    assert runtime.plugins.resolve("serial") is runtime.plugins.resolve("board") is None
    assert runtime.plugins.providers("device") == []
    assert runtime.commands.commands() == before
    assert runtime.commands.resolve("c") is runtime.commands.resolve("i") is None

    runtime.plugins.register(replace(provider("serial"), commands=(first,)), alias="board")
    assert runtime.commands.resolve("check") is runtime.commands.resolve("c") is first
