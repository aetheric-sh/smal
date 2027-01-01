"""Typer entry point for SMAL."""

import sys
from importlib.metadata import version
from typing import Annotated

import typer

from smal.cli.commands import (
    analyze,
    check,
    debug,
    diagram,
    generate,
    replay,
    report,
    simulate,
    validate,
    verify,
)
from smal.cli.display import interactive

app = typer.Typer(
    name="smal",
    help="State Machine Abstraction Language",
    add_completion=False,
    pretty_exceptions_enable=False,
    rich_markup_mode="rich" if interactive(sys.stdout) else None,
    context_settings={"help_option_names": ["-h", "--help"]},
)


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    show_version: Annotated[
        bool, typer.Option("--version", help="Show the installed version.")
    ] = False,
) -> None:
    """Show help when no command is supplied."""
    if show_version:
        typer.echo(f"smal {version('smal-lang')}")
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())


app.command("validate")(validate.run)
app.command("simulate")(simulate.run)
app.command("debug")(debug.run)
app.command("decode")(debug.inspect)
app.command("compare")(debug.check)
app.command("replay")(replay.run)
app.command("analyze")(analyze.run)
app.command("check")(check.run)
app.command("diagram")(diagram.run)
app.command("generate")(generate.run)
app.command("verify")(verify.run)
app.command("report")(report.run)


def main() -> None:
    """Run the installed command."""
    app(prog_name="smal")
