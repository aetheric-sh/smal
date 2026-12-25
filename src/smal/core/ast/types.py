"""Strict structural types for SMAL declarations and expression inputs."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


def _identifier(name: str) -> str:
    if name in {"true", "false", "and", "or", "not", "else"}:
        raise ValueError(f"Reserved identifier {name!r}")
    return name


def _distinct(names: list[str]) -> list[str]:
    if len(names) != len(set(names)):
        raise ValueError("Names must be distinct")
    return names


Identifier = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$"), AfterValidator(_identifier)]
Names = Annotated[list[Identifier], AfterValidator(_distinct)]
Bound = int | Identifier
ExpressionText = Annotated[str, Field(pattern=r"\S")]
Expression = ExpressionText | int | bool
Width = Literal["int8", "int16", "int32", "int64", "uint8", "uint16", "uint32", "uint64"]


class Node(BaseModel):
    """Reject undeclared fields and implicit scalar conversions throughout the AST."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Boolean(Node):
    """Boolean declaration."""

    type: Literal["bool"]


class Integer(Node):
    """Integer with explicit domain bounds."""

    type: Literal["int"]
    min: Bound
    max: Bound


class FixedInteger(Node):
    """Integer with optional constraints on the requested representation."""

    type: Width
    min: Bound | None = Field(default=None, exclude_if=lambda v: v is None)
    max: Bound | None = Field(default=None, exclude_if=lambda v: v is None)

    @field_validator("min", "max")
    @classmethod
    def reject_null(cls, value: Bound | None) -> Bound:
        """Only omitted bounds inherit the representation limits."""
        if value is None:
            raise ValueError("Omit an unspecified bound")
        return value


class EnumReference(Node):
    """Reference to the enum type of a context variable."""

    type: Literal["enum"]
    ref: Identifier


class BooleanVariable(Boolean):
    """Boolean context variable."""

    initial: bool | Identifier


class IntegerVariable(Integer):
    """Bounded integer context variable."""

    initial: Bound


class FixedVariable(FixedInteger):
    """Fixed-width context variable."""

    initial: Bound


class EnumVariable(Node):
    """Context variable declaring a distinct enum domain."""

    type: Literal["enum"]
    values: Names = Field(min_length=1)
    initial: Identifier


Variable = Annotated[
    BooleanVariable | IntegerVariable | FixedVariable | EnumVariable, Field(discriminator="type")
]


class ScalarConstant(Node):
    """A scalar expression evaluated at compile time."""

    type: Literal["bool", "int", Width]
    value: Expression


class EnumConstant(EnumReference):
    """A constant sharing a context enum's type."""

    value: Expression


Constant = Annotated[ScalarConstant | EnumConstant, Field(discriminator="type")]
