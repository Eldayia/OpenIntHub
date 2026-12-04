"""Liveness probe with a database check (``GET /api/v1/health``)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.errors import ApiError
from app.db import get_async_engine
from app.schemas.stats import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
async def health() -> HealthResponse:
    """``200 {"status": "ok"}`` when the app and its database answer, ``503``
    otherwise (the Docker HEALTHCHECK and the reverse proxy rely on it)."""
    try:
        async with get_async_engine().connect() as connection:
            await connection.execute(text("select 1"))
    except (SQLAlchemyError, OSError):
        raise ApiError(503, "database check failed", code="database_unavailable") from None
    return HealthResponse()
