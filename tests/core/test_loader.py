"""SMAL YAML input, source mapping and diagnostics."""

import sys
from pathlib import Path

import pytest

from smal.core.diagnostics import Severity, SourceLocation, SourceSpan
from smal.core.loader import LoadError, load, loads

EXAMPLES = Path(__file__).parents[2] / "examples"


@pytest.mark.parametrize("name", ["counter", "traffic_light", "turnstile", "review"])
def test_machine_files(name: str) -> None:
    """Every reference machine loads with source locations down to its events."""
    path = EXAMPLES / name / f"{name}.smal"
    doc = load(path)
    initial = doc.data["initial"]
    transition = ("states", initial, "transitions", 0)
    assert doc.data["states"][initial]["transitions"][0]["on"] in doc.data["events"]
    assert doc.spans[transition + ("on",)].start.file == str(path)
    assert doc.spans[()].start.line == 1


def test_scalar_resolution() -> None:
    """Preserve YAML 1.2 strings and resolve only supported scalar types."""
    doc = loads("""%YAML 1.2
---
on: [yes, no, off, true, False, NULL, ~, 012, -4, +8, "3", 'true', 2026-12-25]
empty:
literal: |
  true
""")
    assert doc.data == {
        "on": ["yes", "no", "off", True, False, None, None, 12, -4, 8, "3", "true", "2026-12-25"],
        "empty": None,
        "literal": "true\n",
    }


def test_nested_spans() -> None:
    """Paths distinguish repeated keys and count code points, including quotes."""
    doc = loads("items:\n  - {é: 'on'}\n  - {é: off}", file="a.smal")

    def pos(column: int) -> SourceLocation:
        return SourceLocation("a.smal", 2, column)

    assert doc.key_spans["items", 0, "é"] == SourceSpan(pos(6), pos(7))
    assert doc.spans["items", 0, "é"] == SourceSpan(pos(9), pos(13))
    assert doc.spans["items", 0] == SourceSpan(pos(5), pos(14))
    assert doc.spans["items", 1, "é"].start.line == 3


def test_duplicate_key() -> None:
    """Report both declarations even when the second key is quoted."""
    with pytest.raises(LoadError) as caught:
        loads("states:\n  Red: {}\n  'Red': {}", file="m")
    diagnostic = caught.value.diagnostic
    assert diagnostic.code == "SMAL1002"
    assert diagnostic.span.start == SourceLocation("m", 3, 3)
    assert diagnostic.related[0].start == SourceLocation("m", 2, 3)
    assert "Red" in diagnostic.message


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("", "SMAL1003"),
        ("a: b\n---\nc: d", "SMAL1003"),
        ("[]", "SMAL1005"),
        ("true: a", "SMAL1005"),
        ("<<: {}", "SMAL1005"),
        ("? [a, b]\n: c", "SMAL1004"),
        ("a: !!str hello", "SMAL1004"),
        ("!key a: b", "SMAL1004"),
        ("a: &id []", "SMAL1004"),
        ("a: *id", "SMAL1004"),
        ("%YAML 1.1\n---\na: b", "SMAL1004"),
        ("%YAML 1.3\n---\na: b", "SMAL1001"),
        (r'a: "\UFFFFFFFF"', "SMAL1001"),
        (r'a: "\uD800"', "SMAL1001"),
        ("a: " + "[" * 1500 + "]" * 1500, "SMAL1001"),
        ("a: 0xff", "SMAL1006"),
        ("a: 0o77", "SMAL1006"),
        ("a: 1e3", "SMAL1006"),
        ("a: .nan", "SMAL1006"),
        ("a: 1.0", "SMAL1006"),
    ],
)
def test_invalid_documents(text: str, code: str) -> None:
    """Reject unsupported syntax at the loader boundary."""
    with pytest.raises(LoadError) as caught:
        loads(text)
    assert caught.value.diagnostic.code == code
    assert caught.value.diagnostic.severity == Severity.ERROR


def test_syntax_error() -> None:
    """Use the parser's error position for malformed YAML."""
    with pytest.raises(LoadError) as caught:
        loads("a: b\nx: [", file="m")
    assert caught.value.diagnostic.span.start == SourceLocation("m", 2, 5)


def test_invalid_encoding(tmp_path: Path) -> None:
    """Locate invalid UTF-8 after a multibyte character."""
    path = tmp_path / "bad.smal"
    path.write_bytes("a: b\nx: é".encode() + b"\xff")
    with pytest.raises(LoadError) as caught:
        load(path)
    assert caught.value.diagnostic.span.start == SourceLocation(str(path), 2, 5)


def test_oversized_integer() -> None:
    """Surface Python's integer conversion limit as a source diagnostic."""
    limit = sys.get_int_max_str_digits()
    if not limit:
        pytest.skip("Interpreter has no decimal digit limit")
    with pytest.raises(LoadError, match="SMAL1006"):
        loads("a: " + "9" * (limit + 1))
