"""C11 source generation."""

from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from smal.codegen.backend import GeneratedFile
from smal.codegen.c.model import build_model
from smal.codegen.c.options import COptions, DispatchStrategy
from smal.codegen.renderer import render_custom, template_environment
from smal.core.ir import MachineIR
from smal.debug.format import layout


@dataclass(frozen=True, slots=True)
class CBackend:
    """Generate a caller-owned machine API and implementation in memory."""

    options: COptions = COptions()

    def generate(
        self,
        machine: MachineIR,
        *,
        templates: tuple[Path, ...] = (),
        filename: str | None = None,
    ) -> tuple[GeneratedFile, ...]:
        """Render the standard C pair or one artifact per trusted template."""
        if filename is not None and len(templates) != 1:
            raise ValueError("--filename requires exactly one --template")

        model = build_model(machine, self.options)
        names = model.names
        source = {
            DispatchStrategy.TABLE: "table.c.j2",
            DispatchStrategy.MATRIX: "matrix.c.j2",
            DispatchStrategy.SWITCH: "machine.c.j2",
        }[self.options.dispatch]
        context = dict(
            wire=layout(machine, self.options.trace) if model.trace else None,
            model=model,
            names=names,
            types=names.types,
            symbols=names.symbols,
            machine=machine,
            dispatch=self.options.dispatch,
            source_template=source,
        )
        if templates:
            outputs = []
            for template in templates:
                name = filename if filename is not None else template.name.removesuffix(".j2")
                if not name or name == ".." or PureWindowsPath(name).name != name:
                    raise ValueError(f"Expected a single output filename, got {name!r}")
                outputs.append(Path(name))
            if len(set(outputs)) != len(outputs):
                raise ValueError("Multiple templates target the same output filename")
            return tuple(
                GeneratedFile(output, render_custom("smal.codegen.c", template, **context))
                for output, template in zip(outputs, templates, strict=True)
            )

        env = template_environment("smal.codegen.c")
        return tuple(
            GeneratedFile(
                Path(f"{names.file_stem}.{suffix}"),
                env.get_template(template).render(**context),
            )
            for suffix, template in (("h", "machine.h.j2"), ("c", source))
        )
