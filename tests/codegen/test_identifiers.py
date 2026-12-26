"""C identifier allocation across public and member namespaces."""

import re
from dataclasses import replace
from pathlib import Path

import pytest

from smal import Machine
from smal.codegen.c import COptions, map_identifiers
from smal.core.semantics import lower

EXAMPLES = Path(__file__).parents[2] / "examples"

COLLISIONS = """
machine: HTTPServer
initial: ReadData
events: [StartNow, start_now, START_NOW]
constants:
  MAX_EFFECTS: {type: int, value: 1}
  EVENT_START_NOW: {type: int, value: 2}
  ERROR: {type: int, value: 3}
  MAX: {type: int, value: 4}
context:
  switch: {type: bool, initial: true}
  _Bool: {type: bool, initial: false}
  _2nd: {type: bool, initial: true}
  _: {type: bool, initial: false}
  State: {type: enum, values: [read_data, idle], initial: idle}
actions:
  switch:
    params:
      - {name: switch, type: bool}
      - {name: Switch, type: bool}
  report:
    params: [{name: switch, type: bool}]
states:
  ReadData:
    transitions: [{on: StartNow}]
"""


def test_counter_header() -> None:
    """Keep the hand-authored reference API intact."""
    folder = EXAMPLES / "counter"
    names = map_identifiers(lower(Machine.from_file(folder / "counter.smal")))
    assert names.file_stem == names.prefix == "counter"
    assert names.functions["dispatch"] == "counter_dispatch"
    assert names.types["step"] == "counter_step_t"
    assert names.constants["LIMIT"] == "COUNTER_LIMIT"
    assert names.parameters["display"]["value"] == "value"
    expected = set(
        re.findall(
            r"\b(?:counter_\w+|COUNTER_\w+|SMAL_COUNTER_H)\b",
            (folder / "counter.h").read_text(),
        )
    )
    assert expected == {
        names.header_guard,
        names.machine_type,
        *names.functions.values(),
        *names.types.values(),
        *names.symbols.values(),
        *names.states.values(),
        *names.events.values(),
        *names.actions.values(),
        *names.constants.values(),
    }


def test_collisions_and_scopes() -> None:
    """Reserve generated names first and allow independent struct member scopes."""
    ir = lower(Machine.from_yaml(COLLISIONS))
    names = map_identifiers(ir)
    assert names.prefix == "http_server"
    assert names.constants["MAX_EFFECTS"] == "HTTP_SERVER_MAX_EFFECTS_2"
    assert names.constants["ERROR"] == "HTTP_SERVER_ERROR_2"
    assert names.enum_types["State"] == "http_server_state_t_2"
    assert names.enum_members["read_data"] == "HTTP_SERVER_STATE_READ_DATA_2"
    assert set(names.events.values()) == {
        "HTTP_SERVER_EVENT_START_NOW",
        "HTTP_SERVER_EVENT_START_NOW_2",
        "HTTP_SERVER_EVENT_START_NOW_3",
    }
    assert names.constants["EVENT_START_NOW"] == "HTTP_SERVER_EVENT_START_NOW_4"
    assert names.context_fields["switch"] == names.action_fields["switch"] == "switch_2"
    assert names.parameters["report"]["switch"] == "switch_2"
    assert len(set(names.parameters["switch"].values())) == 2
    assert names.context_fields["_Bool"] == "bool_2"
    assert names.context_fields["_2nd"] == "smal_2nd"
    assert names.context_fields["_"] == "smal"
    assert names == map_identifiers(replace(ir, events=ir.events[::-1], context=ir.context[::-1]))
    with pytest.raises(TypeError):
        names.parameters["report"]["switch"] = "bad"


def test_prefix_override() -> None:
    """Preserve file names and field names when changing the public prefix."""
    ir = lower(Machine.from_file(EXAMPLES / "traffic_light/traffic_light.smal"))
    names = map_identifiers(ir, COptions(prefix="device"))
    assert names.file_stem == "traffic_light"
    assert names.header_guard == "SMAL_DEVICE_H"
    assert names.functions["init"] == "device_init"
    assert names.state_handlers["Red"] == "device_dispatch_red"
    assert names.states["Red"] == "DEVICE_STATE_RED"
    assert names.enum_members["idle"] == "DEVICE_MODE_IDLE"
    assert names.context_fields["mode"] == "mode"


def test_standard_header_names() -> None:
    """Avoid both typedefs and macros in the generated C header's includes."""
    ir = lower(Machine.from_yaml(COLLISIONS))
    names = map_identifiers(ir, COptions(prefix="uint8"))
    assert names.machine_type == "uint8_t_2"
    assert names.constants["MAX"] == "UINT8_MAX_2"
