"""Contract tests for in-memory generation and C configuration."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from smal import Machine
from smal.codegen import Backend, GeneratedFile
from smal.codegen.c import CBackend, COptions, DispatchStrategy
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


def test_dispatch_options():
    """Share a public ABI while changing the actual implementation."""
    machine = lower(
        Machine.from_file(Path(__file__).parents[2] / "examples/traffic_light/traffic_light.smal")
    )
    default = CBackend().generate(machine)
    assert COptions().dispatch is DispatchStrategy.TABLE
    switch = CBackend(COptions(dispatch="switch")).generate(machine)
    table = CBackend(COptions(dispatch="table")).generate(machine)
    matrix = CBackend(COptions(dispatch="matrix")).generate(machine)
    assert default == table
    assert switch[0] == matrix[0] == table[0]
    assert "switch (machine->state)" in switch[1].content
    records = table[1].content
    assert "static const traffic_light_transition_t traffic_light_transitions[]" in records
    assert (
        records.count(
            ".source = TRAFFIC_LIGHT_STATE_RED,\n        .event = TRAFFIC_LIGHT_EVENT_ADVANCE,"
        )
        == 2
    )
    assert "switch (" not in records and "handlers[" not in records
    source = matrix[1].content
    assert "switch (" not in source
    assert "handlers[machine->state][event]" in source
    assert source.count("[TRAFFIC_LIGHT_STATE_RED][TRAFFIC_LIGHT_EVENT_ADVANCE]") == 1
    assert "static const traffic_light_handler_fn handlers[3][2]" in source
    with pytest.raises(ValueError, match="DispatchStrategy"):
        COptions(dispatch="invalid")
