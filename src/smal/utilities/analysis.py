"""Resolve machine checks without changing the workspace or personal settings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from smal.utilities.corrections import ALL_CORRECTIONS
from smal.utilities.rules import ALL_RULES

if TYPE_CHECKING:
    from smal.core.workspace import Settings


@dataclass(frozen=True)
class MachineChecks:
    """Checks enabled for one machine analysis."""

    rules: frozenset[str]
    corrections: frozenset[str]

    @classmethod
    def resolve(cls, settings: Settings | None = None, *, inherit: bool = True) -> MachineChecks:
        """Apply named overrides, group defaults and optionally personal preferences."""
        rules = {r.name: settings.rules.resolve(r.name) if settings else "inherit" for r in ALL_RULES}
        corrections = {c.name: settings.corrections.resolve(c.name) if settings else "inherit" for c in ALL_CORRECTIONS}
        personal_rules: dict[str, bool] = {}
        personal_corrections: dict[str, bool] = {}
        if inherit and ("inherit" in rules.values() or "inherit" in corrections.values()):
            from smal.utilities.persistence import SMALPersistence, get_loading_settings

            # Reuse settings when analyzing a machine during persistence deserialization.
            loading = get_loading_settings()
            if loading is None:
                path = SMALPersistence.DEFAULT_PATH
                personal = SMALPersistence.load(path) if path.exists() else SMALPersistence()
                personal_rules, personal_corrections = personal.rules, personal.corrections
            else:
                personal_rules, personal_corrections = loading

        def enabled(policies: dict[str, str], preferences: dict[str, bool], *, default: bool) -> frozenset[str]:
            return frozenset(
                name for name, policy in policies.items() if policy == "enforce" or (policy == "inherit" and inherit and preferences.get(name, default))
            )

        return cls(enabled(rules, personal_rules, default=True), enabled(corrections, personal_corrections, default=False))
