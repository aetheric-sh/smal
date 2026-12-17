"""Tests for plugin authors' public API."""

from dataclasses import replace

import pytest
from pydantic import ValidationError

from smal.plugins import PLUGIN_API_VERSION, Plugin, PluginFactory, PluginMetadata
from smal.plugins.bundled.state_machines.validate import VALIDATE


class Simulator:
    """Minimal capability without device or REPL dependencies."""

    capability_id = "simulator"


def metadata(api_version: int = 1) -> PluginMetadata:
    """Describe a plugin with its own release number."""
    return PluginMetadata(id="state_machines", name="State machines", version="2.0.0rc1", api_version=api_version)


def test_factory() -> None:
    """Keep command identity and accept providers with one or both contribution types."""

    def get_plugin() -> Plugin:
        return Plugin(metadata=metadata(), commands=(VALIDATE,))

    factory: PluginFactory = get_plugin
    assert factory().commands[0] is VALIDATE
    simulator = Simulator()
    assert Plugin(metadata=metadata(), capabilities=(simulator,)).capabilities == (simulator,)
    assert Plugin(metadata=metadata(), commands=(VALIDATE,), capabilities=(simulator,)).metadata.api_version == PLUGIN_API_VERSION


def test_incompatible_api() -> None:
    """Report the provider and both API versions."""
    with pytest.raises(ValueError, match=r"state_machines.*API 2.*API 1"):
        Plugin(metadata=metadata(2), commands=(VALIDATE,))


def test_invalid_contributions() -> None:
    """Reject ambiguous or missing contributions before a registry is involved."""
    with pytest.raises(ValueError, match="at least one"):
        Plugin(metadata=metadata())
    with pytest.raises(ValueError, match="belongs to"):
        Plugin(metadata=metadata(), commands=(replace(VALIDATE, provider="other"),))
    with pytest.raises(ValueError, match="Duplicate command"):
        Plugin(metadata=metadata(), commands=(VALIDATE, replace(VALIDATE, name="inspect", aliases=("validate",))))
    with pytest.raises(ValueError, match="Duplicate capability"):
        Plugin(metadata=metadata(), capabilities=(Simulator(), Simulator()))
    with pytest.raises(TypeError, match="Capability"):
        Plugin(metadata=metadata(), capabilities=(object(),))


@pytest.mark.parametrize(("field", "value"), [("id", "bad id"), ("version", "invalid"), ("api_version", True), ("name", " ")])
def test_invalid_metadata(field: str, value: object) -> None:
    """Validate identity and release data separately from the API version."""
    with pytest.raises(ValidationError):
        PluginMetadata.model_validate({**metadata().model_dump(), field: value})
