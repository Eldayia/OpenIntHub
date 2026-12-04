"""Engines and session factories.

Two engines are built lazily from the settings so importing this module never
opens a connection or requires ``DATABASE_URL`` to be set:

- a sync engine (``psycopg``) for Alembic, the worker and the CLI;
- an async engine (``psycopg_async``) for FastAPI.
"""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

__all__ = [
    "dispose_async_engine",
    "dispose_sync_engine",
    "get_async_engine",
    "get_async_session",
    "get_async_session_factory",
    "get_sync_engine",
    "get_sync_session_factory",
    "session_scope",
]


@lru_cache(maxsize=1)
def get_sync_engine() -> Engine:
    """Sync engine (``pool_pre_ping`` survives database restarts)."""
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache(maxsize=1)
def get_async_engine() -> AsyncEngine:
    """Async engine for the FastAPI layer."""
    return create_async_engine(get_settings().database_url_async, pool_pre_ping=True)


def get_sync_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_sync_engine(), expire_on_commit=False)


def get_async_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(bind=get_async_engine(), expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Sync session that commits on success and rolls back on error."""
    session = get_sync_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@asynccontextmanager
async def get_async_session() -> AsyncIterator[AsyncSession]:
    """Async session usable as a FastAPI dependency (``async with``)."""
    session = get_async_session_factory()()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


def dispose_sync_engine() -> None:
    """Dispose and forget the cached sync engine (tests, settings reload)."""
    if get_sync_engine.cache_info().currsize:
        get_sync_engine().dispose()
    get_sync_engine.cache_clear()


async def dispose_async_engine() -> None:
    """Dispose and forget the cached async engine."""
    if get_async_engine.cache_info().currsize:
        await get_async_engine().dispose()
    get_async_engine.cache_clear()
