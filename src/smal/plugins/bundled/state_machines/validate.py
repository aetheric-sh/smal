"""Validate machine definitions and code generation templates."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import cmd2
from pydantic import BaseModel

from smal.core.command import Command
from smal.core.render import Diagnostic, Response
from smal.plugins.bundled.state_machines.templates import JinjaTemplateValidator
from smal.utilities.constants import SupportedFileExtensions

if TYPE_CHECKING:
    from smal.core.context import Runtime


class ValidateArgs(BaseModel):
    """Validation options."""

    file: Path
    enforce_rules: bool = False


class Validation(BaseModel):
    """Validation summary."""

    file: Path
    valid: bool

    def __str__(self) -> str:
        """Summarize the file outcome."""
        return f"{self.file}: {'valid' if self.valid else 'invalid'}"


def parser() -> cmd2.Cmd2ArgumentParser:
    """Build an independent parser for each frontend."""
    result = cmd2.Cmd2ArgumentParser()
    result.add_argument("file", type=Path, completer=cmd2.Cmd.path_complete, help="Machine or template to validate.")
    result.add_argument("-e", "--enforce-rules", action="store_true", help="Also apply personal settings for rules and corrections inherited by the workspace.")
    return result


def validate(runtime: Runtime, args: ValidateArgs) -> Response[Validation]:
    """Check the file without changing persisted rule settings."""
    path = runtime.resources.resolve_input(args.file, "machines", "templates")
    diagnostics = ()
    try:
        if SupportedFileExtensions.is_smal_file(path):
            runtime.load_machine(path, inherit=args.enforce_rules)
            ok = True
        elif path.suffix.lower() in JinjaTemplateValidator.VALID_EXTENSIONS:
            report = JinjaTemplateValidator(path).validate()
            ok = report.ok
            diagnostics = tuple(
                Diagnostic(message=item.message, severity=item.severity.value, code=item.code, location=item.location) for item in report.issues
            )
        else:
            diagnostics = (Diagnostic(message=f"Unsupported file extension: {path.suffix}"),)
            ok = False
    except Exception as exc:  # noqa: BLE001 - Schema, template and rule failures are user-facing diagnostics.
        diagnostics = (Diagnostic(message=str(exc)),)
        ok = False
    return Response[Validation](ok=ok, data=Validation(file=path, valid=ok), diagnostics=diagnostics)


VALIDATE = Command("validate", "state_machines", "Validate a SMAL machine or Jinja template.", parser, ValidateArgs, validate)
