"""Exercise external templates through the in-memory backend and the CLI."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from smal import Machine
from smal.cli.app import app
from smal.codegen.c import CBackend, COptions, DispatchStrategy
from smal.core.semantics import lower

ROOT = Path(__file__).parents[2]
COUNTER = ROOT / "examples/counter/counter.smal"
ENUMS = ROOT / "examples/templates/enums.h.j2"


def generate(output, *args):
    """Generate the counter with user-specified template options."""
    return CliRunner().invoke(app, ["generate", str(COUNTER), "-o", str(output), *map(str, args)])


@pytest.mark.parametrize("dispatch", list(DispatchStrategy))
def test_wrap_packaged_templates(tmp_path, dispatch):
    """A same-named entry file can extend the packaged strategy or include the header."""
    machine = lower(Machine.from_file(COUNTER))
    backend = CBackend(COptions(prefix="api", dispatch=dispatch))
    header, source = backend.generate(machine)
    h = tmp_path / "machine.h.j2"
    h.write_text('{% include "machine.h.j2" %}')
    c = tmp_path / "custom.c.j2"
    c.write_text("{% extends source_template %}")
    wrapped = backend.generate(machine, templates=(h, c))
    assert [f.path.name for f in wrapped] == ["machine.h", "custom.c"]
    assert [f.content for f in wrapped] == [header.content, source.content]
    assert not (tmp_path / "custom.c").exists()
    c.write_text(
        "{% extends source_template %}{% block handlers %}"
        "/* {{ machine.name }} */{{ super() }}{% endblock %}"
    )
    (custom,) = backend.generate(machine, templates=(c,))
    assert custom.content.replace("/* Counter */", "", 1) == source.content
    assert "/* Counter */" in custom.content


def test_local_helpers_and_builtins(tmp_path):
    """Use sibling helpers without allowing local files to shadow built-in macros."""
    (tmp_path / "macros").mkdir()
    (tmp_path / "macros/declarations.j2").write_text("shadowed")
    (tmp_path / "banner.j2").write_text("/* {{ machine.name }}: {{ dispatch }} */\n")
    template = tmp_path / "host.h.j2"
    template.write_text("""{% include "banner.j2" %}
{% import "macros/machine.j2" as api %}
{% import "macros/effects.j2" as effects %}
{{ api.context(model) }}
{{ effects.declarations(model) }}
{{ api.public_api(model) }}
{{ names.file_stem }} {{ types.state }} {{ symbols.MAX_EFFECTS }}
""")
    output = tmp_path / "out"
    result = generate(
        output, "--template", template, "-t", ENUMS, "--prefix", "device", "--dispatch", "matrix"
    )
    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == [str(output / n) for n in ("host.h", "enums.h")]
    host = (output / "host.h").read_text()
    assert host.startswith("/* Counter: matrix */")
    assert "device_context_t" in host and "device_display_args_t" in host
    assert "device_dispatch(" in host and "counter device_state_t DEVICE_MAX_EFFECTS" in host
    assert "DEVICE_EVENT_RESET" in (output / "enums.h").read_text()
    assert len(list(output.iterdir())) == 2


def test_filename_and_force(tmp_path):
    """Use an exact filename and preserve existing output protections."""
    args = ("-t", ENUMS, "-n", "custom.h")
    target = tmp_path / "custom.h"
    target.write_text("keep")
    assert generate(tmp_path, *args).exit_code == 2
    assert target.read_text() == "keep"
    assert generate(tmp_path, *args, "--force").exit_code == 0
    assert "COUNTER_STATE_READY" in target.read_text()
    template = tmp_path / "input.j2"
    template.write_text("{{ machine.name }}")
    assert generate(tmp_path, "-t", template, "-n", template.name, "--force").exit_code == 2
    assert template.read_text() == "{{ machine.name }}"


@pytest.mark.parametrize(
    "args",
    [
        ["-n", "x"],
        ["-t", ENUMS, "-t", ENUMS],
        ["-t", ENUMS, "-t", ENUMS, "-n", "x"],
        ["-t", ENUMS, "-n", "../escape"],
        ["-t", ENUMS, "-n", r"..\escape"],
        ["-t", ENUMS, "-n", "/absolute"],
        ["-t", "missing.j2"],
    ],
)
def test_invalid_arguments(tmp_path, args):
    """Reject ambiguous, unsafe or missing paths before writing."""
    output = tmp_path / "out"
    assert generate(output, *args).exit_code == 2
    assert not output.exists()


@pytest.mark.parametrize(
    ("text", "detail"),
    [
        ("{% if %}", ":1:"),
        ("{{ model.typo }}", "typo"),
        ('{% include "missing.j2" %}', "missing.j2"),
        ("{{ 1 / 0 }}", "division by zero"),
    ],
)
def test_invalid_template(tmp_path, text, detail):
    """A bad second render leaves no partial artifacts or Python traceback."""
    template = tmp_path / "bad.h.j2"
    template.write_text(text)
    output = tmp_path / "output"
    result = generate(output, "-t", ENUMS, "-t", template)
    assert result.exit_code == 1
    assert template.name in result.stderr and detail in result.stderr
    assert "Traceback" not in result.stderr
    assert not output.exists()
