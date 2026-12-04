"""Audit feed endpoint (``/changes``), administrator only."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.schemas.admin import AuditPage
from app.security.deps import AdminUser, require_admin
from app.services import admin as service

router = APIRouter(tags=["changes"], dependencies=[Depends(require_admin)])


@router.get("/changes", response_model=AuditPage, summary="Audit feed")
async def list_changes(
    session: DbSession,
    admin: AdminUser,
    entity_type: Annotated[str | None, Query(max_length=64)] = None,
    action: Annotated[str | None, Query(max_length=128)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AuditPage:
    """Who did what, when, from where; narrowed by entity type and/or
    action, newest first."""
    entries, total = await session.run_sync(
        service.list_audit,
        entity_type=entity_type,
        action=action,
        page=page,
        per_page=per_page,
    )
    return AuditPage(items=entries, total=total, page=page, per_page=per_page)
