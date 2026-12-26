"""C11 source generation."""

from dataclasses import dataclass
from pathlib import Path

from smal.codegen.backend import GeneratedFile
from smal.codegen.c.model import build_model
from smal.codegen.c.options import COptions, DispatchStrategy
from smal.codegen.renderer import template_environment
from smal.core.ir import MachineIR


@dataclass(frozen=True, slots=True)
class CBackend:
    """Generate a caller-owned machine API and implementation in memory."""

    options: COptions = COptions()

    def generate(self, machine: MachineIR) -> tuple[GeneratedFile, ...]:
        """Render the public header followed by its C translation unit."""
        model = build_model(machine, self.options)
        env = template_environment("smal.codegen.c")
        names = model.names
        source = {
            DispatchStrategy.TABLE: "table.c.j2",
            DispatchStrategy.MATRIX: "matrix.c.j2",
            DispatchStrategy.SWITCH: "machine.c.j2",
        }[self.options.dispatch]
        return tuple(
            GeneratedFile(
                Path(f"{names.file_stem}.{suffix}"),
                env.get_template(template).render(
                    model=model, names=names, types=names.types, symbols=names.symbols
                ),
            )
            for suffix, template in (("h", "machine.h.j2"), ("c", source))
        )
