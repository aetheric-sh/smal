"""Installation of external SMAL plugins."""

from __future__ import annotations

# TODO: If a user defines a module that serves as a SMAL plugin, it should be possible to install that plugin into the SMAL runtime environment.

# TODO: This module should handle the installation of external SMAL plugins, including:
# - Validating the plugin module (e.g. checking for required functions, classes, etc.)
# - Copying the plugin module to the appropriate location in the SMAL runtime environment (and persist it, if in a workspace)
# - Registering any commands defined in the plugin module with the SMAL command registry
