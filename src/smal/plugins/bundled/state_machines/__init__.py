"""Bundled state machine commands."""

from importlib.metadata import version

from smal.plugins import Plugin, PluginMetadata
from smal.plugins.bundled.state_machines.diagram import DIAGRAM
from smal.plugins.bundled.state_machines.validate import VALIDATE


def get_plugin() -> Plugin:
    """Describe the state machine plugin bundled with this SMAL release."""
    return Plugin(
        metadata=PluginMetadata(id="state_machines", name="State machines", version=version("smal-lang"), api_version=1),
        commands=(VALIDATE, DIAGRAM),
    )
