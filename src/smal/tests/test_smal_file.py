"""Module defining tests for the Machine class, which represents a state machine in the SMAL format."""

from __future__ import annotations  # Until Python 3.14

from typing import TYPE_CHECKING

from smal.schemas.machine import Machine
from smal.utilities.constants import SupportedFileExtensions

if TYPE_CHECKING:
    from pathlib import Path


def test_serde(tmp_path: Path) -> None:
    """Test that serialization/deserialization of Machines work.

    Args:
        tmp_path (Path): Pytest fixture for a temporary directory.

    """
    smal = Machine(machine="TestStateMachine", version="1.0.0", states=[{"name": "Start", "type": "initial"}])
    for supported_ext in SupportedFileExtensions.all():
        path = (tmp_path / "test_machine").with_suffix(supported_ext)
        smal.to_file(path)
        loaded = Machine.from_file(path)
        assert loaded.name == "TestStateMachine"
        assert str(loaded.version) == "1.0.0"
