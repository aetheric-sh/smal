"""Contract tests for in-memory generation and C configuration."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from smal import Machine
from smal.codegen import Backend, GeneratedFile
from smal.codegen.c import COptions
from smal.core.ir import MachineIR
from smal.core.semantics import lower


class ExampleBackend:
    """Exercise the protocol without inheriting from it or using a renderer."""

    def generate(self, machine: MachineIR) -> tuple[GeneratedFile, ...]:
        """Expose resolved states and events as deterministic text files."""
        return (
            GeneratedFile(Path("tables/states.txt"), "\n".join(machine.states)),
            GeneratedFile(Path("tables/events.txt"), "\n".join(machine.events)),
        )


def test_in_memory_generation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pass real IR through a structurally compatible backend without any writes."""
    path = Path(__file__).parents[2] / "examples/counter/counter.smal"
    machine = lower(Machine.from_file(path))
    monkeypatch.chdir(tmp_path)
    backend: Backend = ExampleBackend()
    files = backend.generate(machine)
    assert files == backend.generate(machine)
    assert files == (
        GeneratedFile(Path("tables/states.txt"), "Ready"),
        GeneratedFile(Path("tables/events.txt"), "decrement\nincrement\nreset"),
    )
    assert not list(tmp_path.iterdir())
    with pytest.raises(FrozenInstanceError):
        files[0].content = "changed"


@pytest.mark.parametrize("path", [".", "..", "../a", "a/../b", "/tmp/a", "C:/a", r"..\a"])
def test_invalid_output_paths(path: str) -> None:
    """Keep file destinations relative to the output root."""
    with pytest.raises(ValueError, match="relative output"):
        GeneratedFile(Path(path), "")


def test_c_options() -> None:
    """Default to machine-derived symbols and allow an explicit prefix."""
    assert COptions().prefix is None
    options = COptions(prefix="device_2")
    assert options.prefix == "device_2"
    with pytest.raises(FrozenInstanceError):
        options.prefix = "other"


@pytest.mark.parametrize("prefix", ["", "_private", "2bad", "a-b", "x y", "café"])
def test_invalid_prefix(prefix: str) -> None:
    """Reject prefixes that cannot safely start public C identifiers."""
    with pytest.raises(ValueError, match="C prefix"):
        COptions(prefix=prefix)
