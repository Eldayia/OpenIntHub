"""Shared fixtures.

A throwaway ``postgres:16-alpine`` is started once per session with
testcontainers and migrated to ``head`` with Alembic, and the whole session
shares that one database:

- Tests that use the ORM directly receive a ``db`` session bound to a
  connection whose transaction is rolled back at the end of the test, so they
  never see each other's rows.
- API tests run the real application through ``TestClient`` with its own
  connections, so they commit for real. They use ``clean_db`` (every table
  truncated before and after the test) and the ``admin_client`` /
  ``api_token`` fixtures (or the ``admin_session`` / ``bearer_session`` context
  managers). Every client runs a fresh application with its lifespan.

Docker must be available to run the suite.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session
from testcontainers.community.postgres import PostgresContainer

from app.config import get_settings
from app.db import dispose_sync_engine, get_async_engine
from app.models import Base
from app.security.config import get_security_settings
from app.security.csrf import CSRF_COOKIE, CSRF_HEADER

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DATA_DIR = REPO_ROOT / "data"

API = "/api/v1"
ADMIN_EMAIL = "admin@test.local"
ADMIN_PASSWORD = "AdminPass123!"

# Applied before any application settings are built (``app.main`` is only
# imported inside the helpers below, after this has run).
TEST_ENV = {
    "OPENINT_ENVIRONMENT": "test",
    "OPENINT_SECRET_KEY": "test-secret-key-for-pytest",
    "OPENINT_SECURE_COOKIES": "0",
    "OPENINT_RATE_LIMIT_ENABLED": "0",
    "OPENINT_ADMIN_EMAIL": ADMIN_EMAIL,
    "OPENINT_ADMIN_PASSWORD": ADMIN_PASSWORD,
}
os.environ.update(TEST_ENV)


def alembic_config(bind: Engine) -> Config:
    """Alembic configuration bound to ``bind`` (see migrations/env.py)."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["connection"] = bind
    config.attributes["configure_logger"] = False
    return config


def reset_settings() -> None:
    """Forget the cached settings and engines (tests change ``OPENINT_*`` and
    ``DATABASE_URL`` variables; engines are also bound to one event loop)."""
    get_settings.cache_clear()
    get_security_settings.cache_clear()
    dispose_sync_engine()
    get_async_engine.cache_clear()


def create_app() -> FastAPI:
    """The application factory, imported lazily so ``TEST_ENV`` is applied first."""
    from app.main import create_app as factory

    return factory()


def csrf_headers(client: TestClient) -> dict[str, str]:
    """Headers echoing the double-submit CSRF cookie."""
    token = client.cookies.get(CSRF_COOKIE)
    assert token, "no CSRF cookie: sign in first"
    return {CSRF_HEADER: token}


def replace_cookie(client: TestClient, name: str, value: str) -> None:
    """Overwrite one of the client's cookies in place (same domain and path)."""
    existing = next(cookie for cookie in client.cookies.jar if cookie.name == name)
    client.cookies.set(name, value, domain=existing.domain, path=existing.path)


def login(
    client: TestClient,
    *,
    email: str = ADMIN_EMAIL,
    password: str = ADMIN_PASSWORD,
    totp_code: str | None = None,
) -> dict[str, Any]:
    """Sign ``client`` in; returns the JSON body."""
    payload: dict[str, Any] = {"email": email, "password": password}
    if totp_code is not None:
        payload["totp_code"] = totp_code
    response = client.post(f"{API}/auth/login", json=payload)
    assert response.status_code == 200, response.text
    return dict(response.json())


def mint_token(
    client: TestClient,
    *,
    scopes: list[str],
    name: str = "test token",
    expires_at: str | None = None,
) -> dict[str, Any]:
    """Create an API token through the API; returns the creation body (with
    the plaintext ``token``)."""
    payload: dict[str, Any] = {"name": name, "scopes": scopes}
    if expires_at is not None:
        payload["expires_at"] = expires_at
    response = client.post(f"{API}/tokens", json=payload, headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    return dict(response.json())


@contextmanager
def admin_session() -> Iterator[TestClient]:
    """A fresh application (lifespan run, first admin bootstrapped) with the
    administrator signed in."""
    with TestClient(create_app()) as client:
        login(client)
        yield client


@contextmanager
def bearer_session(token: str) -> Iterator[TestClient]:
    """A fresh application authenticated by an API token only (no cookies, so
    no CSRF either)."""
    with TestClient(create_app()) as client:
        client.headers["Authorization"] = f"Bearer {token}"
        yield client


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """Sync URL of the scratch PostgreSQL container."""
    with PostgresContainer("postgres:16-alpine", driver="psycopg") as postgres:
        yield postgres.get_connection_url()


@pytest.fixture(scope="session", autouse=True)
def app_database(database_url: str) -> Iterator[str]:
    """Point the application at the scratch database for the whole session.

    Autouse so that tests which never request ``db`` (the health probe) still
    get a reachable database."""
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = database_url
    reset_settings()
    yield database_url
    if previous is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = previous
    reset_settings()


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    """Engine on the scratch database, migrated to ``head``."""
    engine = create_engine(database_url)
    command.upgrade(alembic_config(engine), "head")
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _fresh_settings() -> Iterator[None]:
    """Settings and engines are rebuilt for every test."""
    reset_settings()
    yield
    reset_settings()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """Session inside a transaction that is rolled back when the test ends."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def _truncate(engine: Engine) -> None:
    tables = ", ".join(
        table.name for table in Base.metadata.sorted_tables if table.name != "alembic_version"
    )
    with engine.begin() as connection:
        connection.execute(text(f"truncate table {tables} restart identity cascade"))


@pytest.fixture
def clean_db(engine: Engine) -> Iterator[None]:
    """Empty every table around the test (API tests commit for real)."""
    _truncate(engine)
    yield
    _truncate(engine)


@pytest.fixture
def set_env(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Override ``OPENINT_*`` variables for one test; ``None`` unsets one."""

    def _set(**variables: str | None) -> None:
        for key, value in variables.items():
            if value is None:
                monkeypatch.delenv(key, raising=False)
            else:
                monkeypatch.setenv(key, value)
        reset_settings()

    return _set


@pytest.fixture
def admin_client(clean_db: None) -> Iterator[TestClient]:
    """Application with the bootstrapped administrator signed in."""
    with admin_session() as client:
        yield client


@pytest.fixture
def api_token(admin_client: TestClient) -> Callable[..., str]:
    """Create API tokens for the signed-in administrator; returns the plaintext."""

    def _create(*, scopes: list[str], name: str = "test token") -> str:
        return str(mint_token(admin_client, scopes=scopes, name=name)["token"])

    return _create


@pytest.fixture
def seed_data_dir(tmp_path: Path) -> Path:
    """A data directory with the real categories and schemas but no sources.

    Tests write their own ``sources/*.yaml`` inside it.
    """
    (tmp_path / "sources").mkdir()
    (tmp_path / "schema").mkdir()
    shutil.copy(DATA_DIR / "categories.yaml", tmp_path / "categories.yaml")
    for schema in (DATA_DIR / "schema").glob("*.json"):
        shutil.copy(schema, tmp_path / "schema" / schema.name)
    return tmp_path
