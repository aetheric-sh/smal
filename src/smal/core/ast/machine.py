"""Machine declarations, state definitions and public YAML entry points."""

from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Self

from pydantic import (
    Field,
    PrivateAttr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from smal.core.ast.expressions import parse_scalar
from smal.core.ast.types import (
    Boolean,
    Constant,
    EnumReference,
    Expression,
    ExpressionText,
    FixedInteger,
    Identifier,
    Integer,
    Names,
    Node,
    Variable,
)
from smal.core.diagnostics import SourceSpan
from smal.core.expressions.lexer import LexError
from smal.core.expressions.nodes import Expression as ExpressionTree
from smal.core.expressions.parser import ParseError
from smal.core.loader import Document, YamlPath, load, loads


class BooleanParameter(Boolean):
    """Named Boolean parameter."""

    name: Identifier


class IntegerParameter(Integer):
    """Named bounded integer parameter."""

    name: Identifier


class FixedParameter(FixedInteger):
    """Named fixed-width parameter."""

    name: Identifier


class EnumParameter(EnumReference):
    """Named enum parameter."""

    name: Identifier


Parameter = Annotated[
    BooleanParameter | IntegerParameter | FixedParameter | EnumParameter,
    Field(discriminator="type"),
]


class Action(Node):
    """Host action signature with positional parameters."""

    params: list[Parameter] = Field(default_factory=list)

    @field_validator("params")
    @classmethod
    def unique_parameters(cls, params: list[Parameter]) -> list[Parameter]:
        """Require distinct names within each signature."""
        if len({p.name for p in params}) != len(params):
            raise ValueError("Duplicate parameter name")
        return params


class ActionCall(Node):
    """One ordered host effect."""

    call: Identifier
    args: list[Expression] = Field(default_factory=list)


class Transition(Node):
    """Outgoing transition with an implicit source state."""

    on: Identifier
    guard: ExpressionText | bool = True
    target: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    update: dict[Identifier, Expression] = Field(default_factory=dict)
    actions: list[ActionCall] = Field(default_factory=list)

    @field_validator("target")
    @classmethod
    def reject_null(cls, target: str | None) -> str:
        """Use omission for implicit self-transitions."""
        if target is None:
            raise ValueError("Omit the target for a self-transition")
        return target


class State(Node):
    """A state with an explicit list of outgoing transitions."""

    transitions: list[Transition]


class Machine(Node):
    """Validated declarations with source maps and parsed expression trees."""

    machine: Identifier
    initial: Identifier
    events: Names = Field(min_length=1)
    constants: dict[Identifier, Constant] = Field(default_factory=dict)
    context: dict[Identifier, Variable] = Field(default_factory=dict)
    guards: dict[Identifier, ExpressionText | bool] = Field(default_factory=dict)
    invariants: dict[Identifier, ExpressionText | bool] = Field(default_factory=dict)
    actions: dict[Identifier, Action] = Field(default_factory=dict)
    states: dict[Identifier, State] = Field(min_length=1)
    final: Names = Field(default_factory=list)

    _spans: dict[YamlPath, SourceSpan] = PrivateAttr(default_factory=dict)
    _keys: dict[YamlPath, SourceSpan] = PrivateAttr(default_factory=dict)

    _expressions: dict[YamlPath, ExpressionTree] = PrivateAttr(default_factory=dict)

    def _expression_fields(self) -> Iterator[tuple[YamlPath, Expression]]:
        for name, constant in self.constants.items():
            yield ("constants", name, "value"), constant.value
        for section, predicates in (("guards", self.guards), ("invariants", self.invariants)):
            for name, predicate in predicates.items():
                yield (section, name), predicate
        for state, definition in self.states.items():
            for index, transition in enumerate(definition.transitions):
                path = ("states", state, "transitions", index)
                if "guard" in transition.model_fields_set and transition.guard != "else":
                    yield (*path, "guard"), transition.guard
                for name, value in transition.update.items():
                    yield (*path, "update", name), value
                for i, action in enumerate(transition.actions):
                    for j, arg in enumerate(action.args):
                        yield (*path, "actions", i, "args", j), arg

    @model_validator(mode="after")
    def parse_expressions(self, info: ValidationInfo) -> Self:
        """Parse authored expressions once, reporting failures at their YAML paths."""
        document = info.context if isinstance(info.context, Document) else None
        if document:
            self._spans = document.spans
            self._keys = document.key_spans
        errors = []
        for path, value in self._expression_fields():
            try:
                self._expressions[path] = parse_scalar(value, path, document)
            except (LexError, ParseError) as error:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": path,
                        "input": value,
                        "ctx": {"error": error},
                    }
                )
        if errors:
            raise ValidationError.from_exception_data(type(self).__name__, errors)
        return self

    def expression(self, path: YamlPath) -> ExpressionTree | None:
        """Return the parsed tree at validation time, or None for non-expression paths."""
        return self._expressions.get(path)

    @field_validator("guards")
    @classmethod
    def reject_fallback(cls, guards: dict[str, str | bool]) -> dict[str, str | bool]:
        """Reserve fallback syntax for transition guards."""
        if "else" in guards.values():
            raise ValueError("Only transition guards may use else")
        return guards

    def span(self, path: YamlPath = (), *, key: bool = False) -> SourceSpan | None:
        """Find a source span, or None for omitted fields or programmatic models."""
        return (self._keys if key else self._spans).get(path)

    @classmethod
    def _from_document(cls, document: Document) -> Self:
        return cls.model_validate(document.data, context=document)

    @classmethod
    def from_file(cls, path: str | Path) -> Self:
        """Decode and structurally validate a UTF-8 machine file."""
        return cls._from_document(load(path))

    @classmethod
    def from_yaml(cls, text: str, *, file: str = "<string>") -> Self:
        """Decode and structurally validate YAML with an optional source name."""
        return cls._from_document(loads(text, file=file))
