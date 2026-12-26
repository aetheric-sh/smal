"""C source generation."""

from smal.codegen.c.backend import CBackend
from smal.codegen.c.expressions import emit_expression, emit_literal
from smal.codegen.c.identifiers import CIdentifiers, map_identifiers
from smal.codegen.c.model import CModel, build_model
from smal.codegen.c.options import COptions, DispatchStrategy
from smal.codegen.c.statements import emit_statements
from smal.codegen.c.types import CTypeError, CTypes, map_types

__all__ = [
    "CBackend",
    "CIdentifiers",
    "CModel",
    "COptions",
    "CTypeError",
    "CTypes",
    "DispatchStrategy",
    "build_model",
    "emit_expression",
    "emit_literal",
    "emit_statements",
    "map_identifiers",
    "map_types",
]
