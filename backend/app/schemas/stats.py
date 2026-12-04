"""Dashboard statistics and health payloads."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from app import __version__


class Totals(BaseModel):
    """Counts shown on the dashboard (sources are counted when not archived)."""

    sources: int
    categories: int
    free: int
    open_source: int
    recent: int
    verified: int
    unavailable: int
    pricing_unknown: int
    pending_submissions: int


class AuditEntry(BaseModel):
    """One audit trail row."""

    id: UUID
    action: str
    entity_type: str | None
    entity_id: str | None
    details: dict[str, Any]
    ip: str | None
    user_email: str | None
    created_at: datetime


class UpcomingVerification(BaseModel):
    """An enabled scheduled job and when it runs next."""

    id: UUID
    job_type: str
    schedule_cron: str
    next_run_at: datetime


class StatsResponse(BaseModel):
    """Payload of ``GET /stats``."""

    totals: Totals
    generated_at: datetime
    favorites_count: int = 0
    recent_changes: list[AuditEntry] = []
    upcoming_verifications: list[UpcomingVerification] = []


class HealthResponse(BaseModel):
    """Payload of ``GET /api/v1/health`` (liveness + database check)."""

    status: Literal["ok"] = "ok"
    version: str = __version__
