"""Shared fixtures: isolated environment and config directory, a mocked API, a runner."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import respx
from typer.testing import CliRunner

from openint.config import render_document

ConfigWriter = Callable[..., Path]


@pytest.fixture(autouse=True)
def config_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """No inherited server settings or colour forcing, a private config
    directory (returned) and a wide console so tables do not wrap."""
    for var in ("OPENINT_URL", "OPENINT_TOKEN", "NO_COLOR", "FORCE_COLOR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("COLUMNS", "200")
    return tmp_path / "xdg" / "openint" / "config.toml"


@pytest.fixture(autouse=True)
def api() -> Iterator[respx.MockRouter]:
    """Every httpx request is intercepted; unmatched ones raise."""
    with respx.mock(assert_all_called=False) as mock:
        yield mock


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> str:
    """Server URL and token through the environment; returns the API base URL."""
    from samples import BASE, TOKEN

    monkeypatch.setenv("OPENINT_URL", BASE)
    monkeypatch.setenv("OPENINT_TOKEN", TOKEN)
    return f"{BASE}/api/v1"


@pytest.fixture
def write_config() -> ConfigWriter:
    """Writes a config file in the isolated directory and returns its path."""

    def write(
        url: str | None = None, token: str | None = None, *, raw: str | None = None
    ) -> Path:
        path = Path(os.environ["XDG_CONFIG_HOME"]) / "openint" / "config.toml"
        path.parent.mkdir(parents=True)
        text = raw if raw is not None else render_document({"url": url, "token": token})
        path.write_text(text, encoding="utf-8")
        return path

    return write
