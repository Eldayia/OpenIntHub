"""Alembic migration environment.

The database URL is resolved in this order:

1. ``config.attributes["connection"]``: an ``Engine`` or ``Connection`` handed
   over by an in-process caller (tests, API startup);
2. the ``sqlalchemy.url`` key of ``alembic.ini`` (normally empty);
3. the ``DATABASE_URL`` environment variable;
4. the fallback from ``app.config.Settings`` (same variable, with its dev
   default).

Model metadata (``app.models.Base``) is used for autogenerate and
``alembic check``.
"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import Engine, create_engine, pool
from sqlalchemy.engine import Connection

# Alembic is run from backend/ in practice, but make `app` importable anyway.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.models import Base  # noqa: E402

config = context.config

# In-process callers (tests) set attributes["configure_logger"] = False so
# alembic.ini's logging section does not override theirs.
if config.attributes.get("configure_logger", True) and config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def resolve_url() -> str:
    """Database URL for offline mode and when no connection is supplied."""
    url = config.attributes.get("sqlalchemy_url") or config.get_main_option("sqlalchemy.url")
    if url:
        return str(url)
    env_url = os.environ.get("DATABASE_URL")
    if env_url:
        return env_url
    return get_settings().database_url


def run_migrations_offline() -> None:
    """Emit SQL to stdout without a DBAPI connection."""
    context.configure(
        url=resolve_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable: Engine | Connection | None = config.attributes.get("connection", None)

    if connectable is None:
        connectable = create_engine(resolve_url(), poolclass=pool.NullPool)

    if isinstance(connectable, Engine):
        with connectable.connect() as connection:
            run_migrations(connection)
        connectable.dispose()
    else:
        run_migrations(connectable)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
