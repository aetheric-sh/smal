"""Workspace manifest validation and YAML round trips."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from smal.core.workspace import Extension, Invocation, Workspace

MINIMAL = 'schema: 1\nname: Demo\nsupported_smal_version: ">=0.6.6, <0.7.0"\n'


def test_turnstile(tmp_path: Path) -> None:
    """Exercise the checked-in example through both file APIs."""
    example = Path(__file__).resolve().parents[3] / "examples" / "turnstile.smalws"
    workspace = Workspace.from_file(example)
    assert workspace.schema_version == 1
    assert workspace.commands["check"] == Invocation(run="validate", args=["machine.smal"])
    assert workspace.settings.rules.default == "enforce"
    assert workspace.settings.corrections.default == "disable"
    workspace.settings.format = "json"
    path = tmp_path / "copy.smalws"
    workspace.to_file(path)
    assert Workspace.from_file(path) == workspace


def test_yaml_round_trip() -> None:
    """Keep extension references inert and preserve literal tokens and overrides."""
    workspace = Workspace.from_yaml(
        MINIMAL
        + """
description: Démo
resources:
  machines: ["**/*.smal"]
  scripts: ["scripts/*.smalscr"]
  templates: ["templates/*.j2"]
plugins:
  firmware: {path: extensions/firmware.py}
commands:
  flash: {path: flash.py}
  check: {run: validate, args: ["a b.smal", "true", "1", "|"]}
settings:
  rules:
    default: enforce
    overrides: {all-states-must-be-reachable: disable}
  corrections:
    overrides: {hide-composite-to-initial-substate-transitions: enforce}
"""
    )
    assert workspace.commands["flash"] == Extension(path="flash.py")
    assert workspace.settings.rules.resolve("all-states-must-be-reachable") == "disable"
    assert workspace.settings.rules.resolve("forks-require-single-in-multi-out") == "enforce"
    assert Workspace.from_yaml(workspace.to_yaml()) == workspace


def test_minimal() -> None:
    """Keep the public schema key and supply defaults for omitted sections."""
    workspace = Workspace(schema_version=1, name="Demo", supported_smal_version=">=0.6.6, <0.7.0")
    assert yaml.safe_load(workspace.to_yaml()) == yaml.safe_load(MINIMAL)
    assert workspace.settings.rules.default == "inherit"
    assert workspace.settings.format == "text"


@pytest.mark.parametrize(
    "text",
    [MINIMAL.replace("schema: 1", value) for value in ("schema: true", "schema: 2", "schema_version: 1", "")]
    + [
        MINIMAL.replace("Demo", "''"),
        MINIMAL.replace(">=0.6.6", ">=bad"),
        MINIMAL + "unexpected: true",
        MINIMAL + "commands: {check: {run: validate, path: check.py}}",
        MINIMAL + "commands: {check: {run: validate, args: [1]}}",
        MINIMAL + "plugins: {unsafe: {path: ../outside.py}}",
        MINIMAL + "resources: {machines: [/absolute.smal]}",
    ],
)
def test_invalid_manifest(text: str) -> None:
    """Reject invalid field values and ambiguous command definitions."""
    with pytest.raises(ValidationError):
        Workspace.from_yaml(text)


def test_duplicate_keys(tmp_path: Path) -> None:
    """Reject duplicate nested keys with the source file in the diagnostic."""
    path = tmp_path / "broken.smalws"
    path.write_text(MINIMAL + "settings: {format: json, format: text}", encoding="utf-8")
    with pytest.raises(ValueError, match=r"broken\.smalws.*unique string key"):
        Workspace.from_file(path)


def test_invalid_edit_preserves_file(tmp_path: Path) -> None:
    """Recheck mutable collections before overwriting a manifest."""
    path = tmp_path / "edited.smalws"
    path.write_text(MINIMAL, encoding="utf-8")
    workspace = Workspace.from_file(path)
    workspace.resources.machines.append("../outside.smal")
    with pytest.raises(ValidationError):
        workspace.to_file(path)
    assert path.read_text(encoding="utf-8") == MINIMAL


@pytest.mark.parametrize(
    ("group", "invalid_name"),
    [("rules", "hide-composite-to-initial-substate-transitions"), ("corrections", "all-states-must-be-reachable")],
)
def test_policy_names(group: str, invalid_name: str) -> None:
    """Reject names from the other group during parsing and nested assignment."""
    with pytest.raises(ValidationError) as error:
        Workspace.from_yaml(MINIMAL + f"settings:\n  {group}:\n    overrides:\n      {invalid_name}: enforce")
    assert error.value.errors()[0]["loc"] == ("settings", group, "overrides")

    settings = Workspace.from_yaml(MINIMAL).settings
    policy = settings.rules if group == "rules" else settings.corrections
    with pytest.raises(ValidationError, match="nonexistent"):
        policy.overrides = {"nonexistent": "disable"}
    assert policy.overrides == {}


def test_invalid_correction_default() -> None:
    """Check the policy value itself fails validation."""
    with pytest.raises(ValidationError) as error:
        Workspace.from_yaml(MINIMAL + "settings: {corrections: {default: always}}")
    assert error.value.errors()[0]["loc"] == ("settings", "corrections", "default")


@pytest.mark.parametrize(
    ("requirement", "accepted", "rejected"),
    [
        ("0.6.6", "0.6.6", "0.6.7"),
        ("==0.6.6", "0.6.6", "0.6.5"),
        ("==0.6.*", "0.6.99", "0.7.0"),
        ("~=0.6.6", "0.6.7", "0.7.0"),
        ("~=1.2", "1.9", "2.0"),
        (">=0.6.6 <0.7.0", "0.6.6", "0.7.0"),
        (">= 0.6, < 1, != 0.7.2", "0.7.3", "0.7.2"),
        (">0.6, <=1", "1.0", "0.6.0"),
        ("!=0.7.*", "0.8", "0.7.5"),
        (">=0.6", "0.7", "0.7rc1"),
        (">=0.7.0rc1, <0.8", "0.7.0rc1", "0.7.0b1"),
    ],
)
def test_supported_versions(requirement: str, accepted: str, rejected: str) -> None:
    """Use the same version semantics after a YAML round trip."""
    workspace = Workspace(schema_version=1, name="Demo", supported_smal_version=requirement)
    restored = Workspace.from_yaml(workspace.to_yaml())
    assert restored.supported_smal_version == requirement
    assert restored.supports_smal_version(accepted)
    assert not restored.supports_smal_version(rejected)


@pytest.mark.parametrize("invalid", ["", "  ", ",", "===", ">=1,,<2", ">=1,", "1.2.*", ">=1.*", "~=1", "^1.2", "1 || 2", ">=bad"])
def test_invalid_versions(invalid: str) -> None:
    """Reject malformed requirements at assignment time."""
    workspace = Workspace.from_yaml(MINIMAL)
    with pytest.raises(ValidationError, match="supported_smal_version"):
        workspace.supported_smal_version = invalid
