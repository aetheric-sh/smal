"""Present YAML, structural and expression errors as SMAL diagnostics."""

from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from smal.core.ast.machine import Machine
from smal.core.diagnostics import Diagnostic, Severity, ValidationPhase, ValidationProgress
from smal.core.expressions.lexer import LexError
from smal.core.expressions.parser import ParseError
from smal.core.ir import MachineIR
from smal.core.loader import Document, LoadError, YamlPath, load
from smal.core.semantics import SemanticError, lower
from smal.core.semantics.lowering import DEFAULT_SEARCH_LIMIT


def _source_path(loc: YamlPath, document: Document) -> YamlPath:
    # Discriminated unions insert the selected type between a declaration
    # and its fields. It has no corresponding level in the YAML mapping.
    if loc[0] in ("context", "constants") and len(loc) > 3:
        loc = loc[:2] + loc[3:]
    elif loc[0] == "actions" and len(loc) > 5 and loc[2] == "params":
        loc = loc[:4] + loc[5:]
    # Scalar unions append one synthetic label for each alternative.
    while loc not in document.spans:
        loc = loc[:-1]
    return loc


def _structural_errors(document: Document, error: ValidationError) -> list[Diagnostic]:
    diagnostics = []
    for detail in error.errors(include_url=False):
        cause = detail.get("ctx", {}).get("error")
        if isinstance(cause, (LexError, ParseError)):
            diagnostics.append(cause.diagnostic)
            continue

        kind = detail["type"]
        loc = detail["loc"]
        path = _source_path(loc, document)
        span = document.spans[path]
        code = "SMAL1203"
        message = detail["msg"].removeprefix("Value error, ")
        if kind in ("missing", "union_tag_not_found"):
            field = "type" if kind == "union_tag_not_found" else loc[-1]
            code, message = "SMAL1201", f"Missing required field {field!r}"
        elif kind == "extra_forbidden":
            span = document.key_spans[path]
            code, message = "SMAL1202", f"Unknown field {path[-1]!r}"
        elif kind == "union_tag_invalid":
            span = document.spans[(*path, "type")]
            message = f"Unknown type {detail['ctx']['tag']!r}"
        elif loc[-1] == "[key]":
            span = document.key_spans[path]
            message = f"Invalid identifier {path[-1]!r}"
        elif loc[-1] != path[-1]:
            message = f"Invalid value for {path[-1]!r}"
        diagnostics.append(Diagnostic(code, Severity.ERROR, message, span))

    # Multiple rejected scalar alternatives describe the same bad input.
    return sorted(
        dict.fromkeys(diagnostics), key=lambda d: (d.span.start.line, d.span.start.column)
    )


@dataclass(frozen=True, slots=True)
class ValidatedMachine:
    """Original declarations and the validated IR from the same parse."""

    source: Machine
    ir: MachineIR


def analyze_source(
    path: str | Path,
    *,
    search_limit: int = DEFAULT_SEARCH_LIMIT,
    progress: ValidationProgress | None = None,
) -> tuple[ValidatedMachine | None, list[Diagnostic]]:
    """Retain authored expressions for consumers such as diagram renderers."""
    progress = progress or ValidationProgress()
    progress.phase = ValidationPhase.YAML
    try:
        document = load(path)
        progress.phase = ValidationPhase.STRUCTURE
        machine = Machine.model_validate(document.data, context=document)
    except LoadError as error:
        return None, [error.diagnostic]
    except ValidationError as error:
        return None, _structural_errors(document, error)
    try:
        ir = lower(machine, search_limit=search_limit, progress=progress)
        return ValidatedMachine(machine, ir), list(ir.warnings)
    except SemanticError as error:
        return None, [*progress.warnings, error.diagnostic]


def analyze_file(
    path: str | Path,
    *,
    search_limit: int = DEFAULT_SEARCH_LIMIT,
    progress: ValidationProgress | None = None,
) -> tuple[MachineIR | None, list[Diagnostic]]:
    """Check structure, expression syntax and semantics in one file. I/O errors propagate."""
    validated, diagnostics = analyze_source(path, search_limit=search_limit, progress=progress)
    return validated.ir if validated else None, diagnostics


def validate_file(path: str | Path) -> list[Diagnostic]:
    """Return validation diagnostics without retaining the lowered machine."""
    return analyze_file(path)[1]
