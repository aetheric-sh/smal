"""Rendering inputs for the C11 backend."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from smal import Machine
from smal.codegen.c import COptions, build_model
from smal.core.semantics import lower

EXAMPLES = Path(__file__).parents[2] / "examples"


def example(name):
    """Lower a bundled machine."""
    return lower(Machine.from_file(EXAMPLES / name / f"{name}.smal"))


@pytest.mark.parametrize("name", ["counter", "traffic_light", "review", "turnstile"])
def test_repeatable_model(name):
    """Preserve every transition across independent builds."""
    machine = example(name)
    model = build_model(machine)
    assert model == build_model(example(name))
    assert sum(len(c.blocks) for s in model.states for c in s.cases) == len(machine.transitions)
    with pytest.raises(FrozenInstanceError):
        model.initial_state = "changed"


def test_counter_declarations():
    """Resolve constants and action storage before rendering."""
    model = build_model(example("counter"))
    assert [(c.name, c.type, c.literal) for c in model.constants] == [
        ("COUNTER_LIMIT", "uint8_t", "UINT8_C(2)"),
        ("COUNTER_START", "uint8_t", "UINT8_C(0)"),
    ]
    assert model.context[0].initial == "UINT8_C(0)"
    assert model.context_checks == ("machine->context.count <= UINT8_C(2)",)
    (display,) = model.payloads
    assert display.field == "display"
    assert display.parameters[0].type == "uint8_t"
    assert model.max_effects == 1


def test_prefixed_cases():
    """Keep the guarded branch ahead of its fallback."""
    model = build_model(example("traffic_light"), COptions(prefix="device"))
    assert model.enums[-1].members == ("DEVICE_MODE_IDLE", "DEVICE_MODE_CROSSING")
    assert model.context_checks == (
        "(machine->context.mode == DEVICE_MODE_IDLE || "
        "machine->context.mode == DEVICE_MODE_CROSSING)",
    )
    red = next(s for s in model.states if s.name == "DEVICE_STATE_RED")
    advance = next(c for c in red.cases if c.event == "DEVICE_EVENT_ADVANCE")
    guarded, fallback = advance.blocks
    assert "(machine->context).waiting" in guarded
    assert fallback.startswith("if ((!")
    assert fallback.index("DEVICE_ACTION_STOP_WALKING") < fallback.index("DEVICE_ACTION_GREEN")
    assert model.max_effects == 2
    assert not model.payloads


def test_final_states():
    """Omit handlers for final states."""
    model = build_model(example("review"))
    assert model.initial_state == "REVIEW_STATE_PENDING"
    for state in model.states:
        assert bool(state.handler) == bool(state.cases) == (state.name == model.initial_state)
    assert not model.context


def test_no_actions():
    """Keep unused events and omit empty action declarations."""
    model = build_model(
        lower(
            Machine.from_yaml("""
machine: Pulse
initial: Ready
events: [tick, unused]
context:
  offset: {type: int, min: -2, max: 4, initial: -1}
  full: {type: uint8, initial: 0}
states:
  Ready:
    transitions: [{on: tick}]
""")
        )
    )
    assert model.max_effects == 0
    assert not model.actions
    assert len(model.enums) == 4
    assert len(model.enums[1].members) == 2
    assert len(model.states[0].cases) == 1
    assert model.context_checks == (
        "machine->context.offset >= (-INT8_C(2))",
        "machine->context.offset <= INT8_C(4)",
    )


@pytest.mark.parametrize(("count", "storage"), [(255, "uint8_t"), (256, "uint16_t")])
def test_effect_count(count, storage):
    """Size the counter for the largest possible effect count."""
    transition = {"on": "tick", "actions": [{"call": "beep"}] * count}
    machine = Machine.model_validate(
        {
            "machine": "Pulse",
            "initial": "Ready",
            "events": ["tick"],
            "actions": {"beep": {}},
            "states": {"Ready": {"transitions": [transition]}},
        }
    )
    model = build_model(lower(machine))
    assert model.max_effects == count
    assert model.effect_count_type == storage
