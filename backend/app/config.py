"""Application settings, read from environment variables.

Variables without the ``OPENINT_`` prefix are the two database URLs, because
they are shared with other tooling (Alembic, psql, the compose file):

- ``DATABASE_URL``: sync SQLAlchemy URL (``postgresql+psycopg://``).
- ``DATABASE_URL_ASYNC``: async URL (``postgresql+psycopg_async://``). When
  unset it is derived from ``DATABASE_URL`` by swapping the driver.
- ``OPENINT_SECRET_KEY``: session and token signing secret. Empty by default
  so CLIs and tests can build settings without it; the API must refuse to
  start when it is empty.
- ``OPENINT_DATA_DIR``: directory holding ``categories.yaml``,
  ``sources/*.yaml`` and ``schema/`` (defaults to the repository ``data/``).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

SYNC_DRIVER = "psycopg"
ASYNC_DRIVER = "psycopg_async"


def to_async_url(url: str) -> str:
    """Return ``url`` with the SQLAlchemy driver replaced by ``psycopg_async``."""
    scheme, separator, rest = url.partition("://")
    dialect = scheme.split("+", 1)[0]
    if not separator or dialect not in {"postgresql", "postgres"}:
        msg = f"DATABASE_URL must be a postgresql:// URL, got {url!r}"
        raise ValueError(msg)
    return f"{dialect}+{ASYNC_DRIVER}://{rest}"


class Settings(BaseSettings):
    """Environment-backed settings (see module docstring)."""

    model_config = SettingsConfigDict(env_prefix="OPENINT_", extra="ignore", populate_by_name=True)

    app_name: str = "OpenINT Hub"
    environment: Literal["development", "production", "test"] = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"

    secret_key: str = ""

    database_url: str = Field(
        default=f"postgresql+{SYNC_DRIVER}://openint:openint@localhost:5432/openint",
        validation_alias=AliasChoices("DATABASE_URL", "OPENINT_DATABASE_URL"),
    )
    # Empty means "derive it from database_url".
    database_url_async: str = Field(
        default="",
        validation_alias=AliasChoices("DATABASE_URL_ASYNC", "OPENINT_DATABASE_URL_ASYNC"),
    )

    data_dir: Path = REPO_ROOT / "data"

    @model_validator(mode="after")
    def _derive_async_url(self) -> Settings:
        if not self.database_url_async:
            self.database_url_async = to_async_url(self.database_url)
        return self


@lru_cache
def get_settings() -> Settings:
    """Cached settings (call ``get_settings.cache_clear()`` after changing env)."""
    return Settings()
