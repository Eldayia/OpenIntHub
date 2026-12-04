"""Shared API dependencies: database session per request, client address."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_async_session


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Session committed when the request succeeds, rolled back otherwise."""
    async with get_async_session() as session:
        yield session


DbSession = Annotated[AsyncSession, Depends(get_db_session)]


def client_ip(request: Request) -> str | None:
    """Peer address, already rewritten by the proxy-headers middleware."""
    return request.client.host if request.client else None
