"""Mermaid output and validation through the Python API and CLI."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from smal import Machine
from smal.cli.app import app
from smal.core.validation import analyze_source
from smal.diagramming import render_mermaid

ROOT = Path(__file__).parents[1]
EXAMPLES = ROOT / "examples"


@pytest.mark.parametrize("name", ["counter", "review", "traffic_light", "turnstile"])
def test_outputs(name, tmp_path):
    """Preserve every edge and emit identical Mermaid through all three entry points."""
    path = EXAMPLES / name / f"{name}.smal"
    validated, diagnostics = analyze_source(path)
    assert validated and not diagnostics
    content = render_mermaid(validated.source)
    assert content.startswith("stateDiagram-v2\n") and content.endswith("\n")
    assert content.count(" --> ") == 1 + len(validated.ir.transitions) + len(validated.ir.final)
    assert content.count("    state ") == len(validated.ir.states)
    cli = CliRunner()
    result = cli.invoke(app, ["diagram", str(path)], env={"FORCE_COLOR": "1"})
    assert result.exit_code == 0 and not result.stderr
    assert result.stdout == content
    output = tmp_path / "diagrams" / f"{name}.mmd"
    saved = cli.invoke(app, ["diagram", str(path), "--format", "mermaid", "-o", str(output)])
    assert saved.exit_code == 0 and not saved.output
    assert output.read_bytes() == content.encode()


def test_review():
    """Keep final states individually named before their termination markers."""
    machine = Machine.from_file(EXAMPLES / "review/review.smal")
    assert (
        render_mermaid(machine)
        == """stateDiagram-v2
    %% Review
    state "Pending" as S0
    state "Approved" as S1
    state "Rejected" as S2
    [*] --> S0
    S0 --> S1 : approve / publish()
    S0 --> S2 : reject
    S1 --> [*]
    S2 --> [*]
"""
    )


def test_authored_labels():
    """Show guards, constants, implicit self-loops, simultaneous updates and ordered calls."""
    counter = render_mermaid(Machine.from_file(EXAMPLES / "counter/counter.smal"))
    assert counter.count("S0 --> S0") == 3
    assert "increment [count < LIMIT] / count = count + 1, display(count)" in counter
    assert "reset / count = START, display(count)" in counter
    traffic = render_mermaid(Machine.from_file(EXAMPLES / "traffic_light/traffic_light.smal"))
    assert "request [crossing_idle] / waiting = true" in traffic
    assert (
        "advance [waiting and crossing_idle] / waiting = false, mode = crossing, walk()" in traffic
    )
    assert "advance [else] / mode = idle, stop_walking(), green()" in traffic


def test_keywords_and_compact_expressions(tmp_path):
    """Use generated IDs for Mermaid keywords and keep multi-line expressions on one line."""
    path = tmp_path / "keywords.smal"
    path.write_text("""machine: Keywords
initial: state
final: [end]
events: [next]
context:
  n: {type: uint8, initial: 0}
actions:
  log:
    params:
      - {name: number, type: uint8}
      - {name: enabled, type: bool}
states:
  end: {transitions: []}
  state:
    transitions:
      - on: next
        guard: |
          n<5 and
          n>=0
        target: end
        actions: [{call: log, args: [1, false]}]
""")
    result = CliRunner().invoke(app, ["diagram", str(path)])
    assert result.exit_code == 0, result.output
    assert 'state "end" as S0' in result.stdout
    assert "[*] --> S1" in result.stdout
    assert "S1 --> S0 : next [n < 5 and n >= 0] / log(1, false)" in result.stdout


def test_invalid_input(tmp_path):
    """Report errors on stderr before changing the selected destination."""
    output = tmp_path / "saved.mmd"
    output.write_text("previous")
    source = ROOT / "tests/fixtures/invalid/overlap.smal"
    result = CliRunner().invoke(app, ["diagram", str(source), "--output", str(output)])
    assert result.exit_code == 1 and not result.stdout
    assert "SMAL2105" in result.stderr and output.read_text() == "previous"


def test_protected_input(tmp_path):
    """Reject unsupported formats and refuse to overwrite the machine itself."""
    source = tmp_path / "counter.smal"
    original = (EXAMPLES / "counter/counter.smal").read_bytes()
    source.write_bytes(original)
    for args in (["-o", str(source)], ["--format", "svg"]):
        result = CliRunner().invoke(app, ["diagram", str(source), *args])
        assert result.exit_code == 2 and result.stderr and not result.stdout
    assert source.read_bytes() == original
