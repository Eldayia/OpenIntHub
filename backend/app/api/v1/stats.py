"""Dashboard statistics endpoint (``/stats``)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import DbSession
from app.schemas.stats import StatsResponse
from app.security.deps import require_scope
from app.security.tokens import Scope
from app.services.stats import compute_stats

router = APIRouter(tags=["stats"], dependencies=[Depends(require_scope(Scope.STATS_READ))])


@router.get("/stats", response_model=StatsResponse, summary="Dashboard numbers")
async def stats(session: DbSession) -> StatsResponse:
    return await session.run_sync(compute_stats)
