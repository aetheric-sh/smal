"""Terminal-independent command results."""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel

Output = TypeVar("Output", bound=BaseModel)
Format = Literal["text", "json"]


class Diagnostic(BaseModel):
    """One finding, optionally located in the input."""

    message: str
    severity: Literal["error", "warning", "info"] = "error"
    code: str | None = None
    location: tuple[int, int] | None = None

    def text(self) -> str:
        """Format a single diagnostic."""
        where = f"{self.location[0]}:{self.location[1]} " if self.location else ""
        return f"{where}{self.severity}{' ' + self.code if self.code else ''}: {self.message}"


class Response(BaseModel, Generic[Output]):
    """Structured result shared by the CLI and REPL."""

    ok: bool
    data: Output
    diagnostics: tuple[Diagnostic, ...] = ()

    def render(self, output_format: Format) -> str:
        """Use the output model's string representation for the text summary."""
        if output_format == "json":
            return self.model_dump_json()
        return "\n".join([str(self.data), *(item.text() for item in self.diagnostics)])
