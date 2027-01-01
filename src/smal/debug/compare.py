"""Compare observable behavior with strict JSON scalar types."""

import json
from dataclasses import dataclass

from smal.core.interpreter import Observation, RangeError, Step, dispatch
from smal.core.ir import MachineIR
from smal.debug.capture import Capture, sites
from smal.debug.format import Kind, Level, fingerprint


def record(step: Step) -> dict:
    """Return the public JSON representation of a completed step."""
    return {
        "input": step.event,
        "result": step.result,
        "state": step.configuration.state,
        "context": dict(step.configuration.context),
        "effects": [[effect.name, *effect.args] for effect in step.effects],
    }


def difference(expected: dict, actual: dict):
    """Find the first differing field, preserving the distinction between true and 1."""
    for field, value in expected.items():
        before = json.dumps(value, sort_keys=True)
        after = json.dumps(actual[field], sort_keys=True)
        if before != after:
            return field, before, after
    return None


def reference(machine: MachineIR, obs: Observation, level: Level) -> dict:
    """Project the reference dispatch onto the fields promised by a trace level."""
    after = obs.step.configuration if obs.step else obs.before
    data = dict(
        input=obs.event,
        source=obs.before.state,
        state=after.state,
        result=obs.step.result if obs.step else "error",
        selected=obs.selected,
    )
    if level.code >= 2:
        data["changes"] = dict(obs.changes)
    if level == Level.FULL:
        site = 0
        if obs.error:
            expressions = sites(machine.transitions[obs.selected])
            site = next(i for i, e in enumerate(expressions, 1) if e.span == obs.error.span)
        data.update(
            error="range" if obs.error else "none",
            site=site,
            guards=list(obs.guards),
            effects=record(obs.step)["effects"] if obs.step else [],
        )
    return data


@dataclass(frozen=True)
class Report:
    """A divergence, a complete match, or explicitly limited evidence."""

    status: str
    details: tuple[str, ...]


def compare(machine: MachineIR, capture: Capture) -> Report:
    """Compare only synchronized dispatches, retaining evidence of every gap."""
    if capture.fingerprint != fingerprint(machine).hex():
        raise ValueError("Machine fingerprint mismatch")
    current = capture.start
    details = []
    if capture.level != Level.FULL:
        missing = "guards, effects, error details"
        if capture.level == Level.TRANSITIONS:
            missing = "context, " + missing
        details.append("Unchecked fields: " + missing)
    previous = 0
    count = 0
    step_number = 0
    lost = False
    for item in capture.records:
        if item.sequence != previous + 1:
            details.append(f"Gap in records {previous + 1}..{item.sequence - 1}")
            current = None
            lost = True
        previous = item.sequence
        if item.kind == Kind.STEP:
            step_number += 1
        if item.kind == Kind.CHECKPOINT:
            if current is not None and current != item.data:
                details.append(f"Checkpoint {previous}: reference {current}, device {item.data}")
                return Report("divergence", tuple(details))
            current = item.data
        elif item.kind == Kind.STEP and current is not None:
            observed = []
            event = item.data["input"]
            try:
                dispatch(machine, current, event, observer=observed.append)
            except RangeError:
                pass
            obs = observed[0]
            expected = reference(machine, obs, capture.level)
            actual = item.data.copy()
            if capture.level != Level.TRANSITIONS:
                actual["context"] = dict(current.context) | actual["changes"]
                expected["context"] = dict(current.context) | expected["changes"]
            if diff := difference(expected, actual):
                field, left, right = diff
                index = obs.selected
                if index is None:
                    index = obs.guards[-1][0] if obs.guards else actual["selected"]
                span = (
                    obs.error.span
                    if obs.error
                    else (machine.transitions[index].span if index is not None else None)
                )
                location = str(span.start) if span else f"{machine.name}/{current.state}"
                prefix = f"Step {step_number}, " if not lost else ""
                details.append(
                    f"{prefix}Record {previous} ({event}) at {location}, {field}: "
                    f"reference {left}, device {right}"
                )
                return Report("divergence", tuple(details))
            count += 1
            if obs.step:
                current = obs.step.configuration
    if not capture.records or capture.records[-1].kind != Kind.END:
        details.append("Missing end record")
    if not count:
        details.append("No comparable dispatches")
    return Report("incomplete" if details else "match", tuple(details))
