"""Load a single SMAL YAML document without constructing arbitrary YAML objects."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

from ruamel.yaml import YAML
from ruamel.yaml.error import StreamMark, YAMLError
from ruamel.yaml.events import (
    AliasEvent,
    Event,
    MappingEndEvent,
    MappingStartEvent,
    ScalarEvent,
    SequenceEndEvent,
    StreamEndEvent,
)

from smal.core.diagnostics import Diagnostic, Severity, SourceLocation, SourceSpan

YamlPath = tuple[str | int, ...]


@dataclass
class Document:
    """Raw machine data and source maps indexed by mapping keys and sequence indices.

    The empty tuple identifies the document root. A mapping entry has separate
    spans for its key and its value, both indexed by the same path.
    """

    data: dict[str, object] = field(default_factory=dict)
    spans: dict[YamlPath, SourceSpan] = field(default_factory=dict)
    quoted: set[YamlPath] = field(default_factory=set)
    key_spans: dict[YamlPath, SourceSpan] = field(default_factory=dict)


class LoadError(ValueError):
    """A YAML failure with a source-aware SMAL diagnostic."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        """Expose the diagnostic to callers without requiring message parsing."""
        self.diagnostic = diagnostic
        super().__init__(str(diagnostic))


def _fail(code: str, message: str, span: SourceSpan, *related: SourceSpan) -> NoReturn:
    raise LoadError(Diagnostic(code, Severity.ERROR, message, span, related))


def _scalar(event: ScalarEvent, span: SourceSpan) -> object:
    # Resolve plain scalars explicitly. YAML library defaults also recognize
    # timestamps, binary numbers and numeric separators outside the core schema.
    value = event.value
    if re.search(r"[\ud800-\udfff]", value):
        _fail("SMAL1001", "Invalid Unicode scalar value", span)
    if event.style:
        return value
    if value in ("", "~", "null", "Null", "NULL"):
        return None
    if value in ("true", "True", "TRUE", "false", "False", "FALSE"):
        return value.lower() == "true"
    if re.fullmatch(r"[-+]?[0-9]+", value):
        try:
            return int(value)
        except ValueError:
            _fail("SMAL1006", "Integer literal is too long", span)
    if re.fullmatch(r"0o[0-7]+|0x[0-9a-fA-F]+", value):
        _fail("SMAL1006", "Use decimal integer literals", span)
    if re.fullmatch(
        r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?"
        r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN)",
        value,
    ):
        _fail("SMAL1006", "Floating-point values are unsupported", span)
    return value


class _Reader:
    def __init__(self, file: str, text: str) -> None:
        """Track one event stream and its source locations."""
        self.file = file
        self.events = self._parse(text)
        self.doc = Document()

    def _parse(self, text: str) -> Iterator[Event]:
        # Some malformed version directives and Unicode escapes raise built-in
        # exceptions in ruamel.yaml. Restrict this handler to parser iteration.
        try:
            yield from YAML(typ="safe", pure=True).parse(text)
        except (YAMLError, AssertionError, OverflowError, ValueError) as exc:
            mark = getattr(exc, "problem_mark", None)
            pos = self.location(mark) if mark else SourceLocation(self.file, 1, 1)
            message = getattr(exc, "problem", None) or str(exc)
            _fail("SMAL1001", message or "Invalid YAML", SourceSpan(pos, pos))

    def location(self, mark: StreamMark) -> SourceLocation:
        return SourceLocation(self.file, mark.line + 1, mark.column + 1)

    def span(self, event: Event) -> SourceSpan:
        return SourceSpan(self.location(event.start_mark), self.location(event.end_mark))

    def node(self, event: Event, path: YamlPath) -> object:
        start = self.span(event)
        if isinstance(event, AliasEvent) or event.anchor is not None or event.tag is not None:
            _fail("SMAL1004", "Aliases, anchors and explicit tags are unsupported", start)
        if isinstance(event, ScalarEvent):
            self.doc.spans[path] = start
            if event.style in ("'", '"'):
                self.doc.quoted.add(path)
            return _scalar(event, start)

        if isinstance(event, MappingStartEvent):
            value = {}
            while not isinstance(key := next(self.events), MappingEndEvent):
                span = self.span(key)
                if not isinstance(key, ScalarEvent) or key.anchor or key.tag is not None:
                    _fail("SMAL1004", "Expected a plain or quoted scalar key", span)
                name = _scalar(key, span)
                if not isinstance(name, str) or name == "<<":
                    _fail("SMAL1005", "Expected a string key other than <<", span)
                child = (*path, name)
                if name in value:
                    _fail("SMAL1002", f"Duplicate key {name!r}", span, self.doc.key_spans[child])
                self.doc.key_spans[child] = span
                value[name] = self.node(next(self.events), child)
            end = key
        else:
            value = []
            while not isinstance(item := next(self.events), SequenceEndEvent):
                value.append(self.node(item, (*path, len(value))))
            end = item
        self.doc.spans[path] = SourceSpan(start.start, self.location(end.end_mark))
        return value

    def read(self) -> Document:
        next(self.events)  # Stream start
        header = next(self.events)
        if isinstance(header, StreamEndEvent):
            _fail("SMAL1003", "Expected one machine document", self.span(header))
        if header.version not in (None, (1, 2)):
            _fail("SMAL1004", "SMAL requires YAML 1.2", self.span(header))
        try:
            data = self.node(next(self.events), ())
        except RecursionError:
            _fail("SMAL1001", "Excessive YAML nesting", self.span(header))
        if not isinstance(data, dict):
            _fail("SMAL1005", "Expected a machine mapping", self.doc.spans[()])
        self.doc.data = data
        next(self.events)  # Document end
        end = next(self.events)
        if not isinstance(end, StreamEndEvent):
            _fail("SMAL1003", "Expected only one machine document", self.span(end))
        return self.doc


def loads(text: str, *, file: str = "<string>") -> Document:
    """Parse YAML text, leaving machine field validation to the AST parser."""
    return _Reader(file, text).read()


def load(path: str | Path) -> Document:
    """Read a UTF-8 machine file. Filesystem errors propagate to the caller."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        prefix = exc.object[: exc.start].decode("utf-8")
        pos = SourceLocation(str(path), prefix.count("\n") + 1, len(prefix.rsplit("\n", 1)[-1]) + 1)
        _fail("SMAL1001", "Expected UTF-8 input", SourceSpan(pos, pos))
    return loads(text, file=str(path))
