"""Console state, JSON output and the error type shared by all commands.

Human output is French (rich tables on stdout, errors on stderr). With
``--json`` a single JSON document goes to stdout and errors are printed as
``{"error": {...}}`` on stdout too, so stderr stays empty.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NoReturn

import typer
from rich.console import Console

# Exit codes, documented in README.md.
EXIT_OK = 0
EXIT_ERROR = 1  # generic: bad usage, rejected request, server error...
EXIT_AUTH = 2  # missing, invalid, expired token or missing scope
EXIT_NOT_FOUND = 3
EXIT_UNREACHABLE = 4


class CliError(Exception):
    """Fatal error: French message on stderr, or JSON on stdout with ``--json``."""

    def __init__(
        self,
        state: State,
        message: str,
        *,
        code: str,
        exit_code: int,
        message_en: str | None = None,
        http_status: int | None = None,
        api_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.state = state
        self.message = message
        self.code = code
        self.exit_code = exit_code
        self.message_en = message_en or message
        self.http_status = http_status
        self.api_code = api_code

    def report(self) -> None:
        self.state.report_error(self)


@dataclass(frozen=True)
class State:
    """Per-invocation output settings."""

    json_mode: bool
    console: Console

    @classmethod
    def create(cls, *, json_mode: bool, no_color: bool) -> State:
        # Markup is off: every dynamic string is user data and must print as-is.
        # --no-color / NO_COLOR: no colour system at all, so no style (bold and
        # dim included) is rendered; rich's no_color only drops the colours.
        no_color = no_color or bool(os.environ.get("NO_COLOR"))
        console = Console(color_system=None if no_color else "auto", markup=False, highlight=False)
        return cls(json_mode=json_mode, console=console)

    def fail(
        self,
        message: str,
        *,
        code: str = "error",
        exit_code: int = EXIT_ERROR,
        message_en: str | None = None,
        http_status: int | None = None,
        api_code: str | None = None,
    ) -> NoReturn:
        raise CliError(
            self,
            message,
            code=code,
            exit_code=exit_code,
            message_en=message_en,
            http_status=http_status,
            api_code=api_code,
        )

    def emit(self, data: Any, render: Callable[[], None]) -> None:
        """Print ``data`` as JSON, or call ``render`` for the human view."""
        if self.json_mode:
            typer.echo(json.dumps(data, indent=2, ensure_ascii=False))
        else:
            render()

    def report_error(self, error: CliError) -> None:
        if self.json_mode:
            payload: dict[str, Any] = {"code": error.code, "message": error.message_en}
            if error.http_status is not None:
                payload["http_status"] = error.http_status
            if error.api_code is not None:
                payload["api_code"] = error.api_code
            typer.echo(json.dumps({"error": payload}, indent=2, ensure_ascii=False))
        else:
            typer.echo(f"Erreur : {error.message}", err=True)
