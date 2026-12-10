"""The runtime context of SMAL, the lifetime of which can either be ephemeral (for a single command execution) or persistent (such as the REPL process)."""

from __future__ import annotations

# TODO: The context should carry the state of the SMAL runtime, including:
# - The workspace (if any)
# - The rendering format
# - The command registry
# - The command history
# - Any established connections to external services (e.g. databases, APIs, etc.)
