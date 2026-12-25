"""Semantic checks and lowering to the canonical IR."""

from smal.core.semantics.lowering import lower
from smal.core.semantics.resolution import SemanticError

__all__ = ["SemanticError", "lower"]
