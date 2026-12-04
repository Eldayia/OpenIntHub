"""openint - OpenINT Hub command line interface (skeleton).

Every command is a placeholder: it prints "not implemented" and exits with
status 1. The real implementations (talk to the API or the local database)
come later.
"""

from typing import Annotated

import typer

from openint import __version__

NOT_IMPLEMENTED = "not implemented"

app = typer.Typer(
    help="OpenINT Hub CLI (skeleton: commands are not implemented yet).",
    context_settings={"help_option_names": ["-h", "--help"]},
    no_args_is_help=True,
)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"openint {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", help="Show the version and exit.", callback=_version),
    ] = False,
) -> None:
    """OpenINT Hub CLI."""


def _placeholder(name: str) -> None:
    typer.echo(f"{name}: {NOT_IMPLEMENTED}")
    raise typer.Exit(code=1)


@app.command("search")
def search() -> None:
    """Search sources in the catalog."""
    _placeholder("search")


@app.command("add")
def add() -> None:
    """Add a source to the catalog."""
    _placeholder("add")


@app.command("list")
def list_sources() -> None:
    """List the sources of the catalog."""
    _placeholder("list")


@app.command("verify")
def verify() -> None:
    """Verify one or all sources."""
    _placeholder("verify")


@app.command("export")
def export() -> None:
    """Export the catalog."""
    _placeholder("export")


@app.command("submissions")
def submissions() -> None:
    """Manage source submissions."""
    _placeholder("submissions")


@app.command("stats")
def stats() -> None:
    """Show catalog statistics."""
    _placeholder("stats")


if __name__ == "__main__":
    app()
