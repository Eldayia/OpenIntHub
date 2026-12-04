"""Verification endpoints (``/verification``), administrator only."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.api.errors import ApiError
from app.models import CheckType
from app.schemas.admin import (
    VerificationQueueItem,
    VerificationQueuePage,
    VerificationResultPage,
)
from app.schemas.source import VerificationRead
from app.security.deps import AdminUser, require_admin
from app.services import admin as service
from app.services import sources as sources_service

router = APIRouter(tags=["verification"], dependencies=[Depends(require_admin)])


@router.get(
    "/verification/queue",
    response_model=VerificationQueuePage,
    summary="Queued verification jobs",
)
async def verification_queue(
    session: DbSession,
    admin: AdminUser,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> VerificationQueuePage:
    """Every ``verify_*`` job still queued or running, in claim order."""
    jobs, total = await session.run_sync(
        service.list_verification_queue, page=page, per_page=per_page
    )
    return VerificationQueuePage(
        items=[VerificationQueueItem.model_validate(job) for job in jobs],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.get(
    "/verification/results",
    response_model=VerificationResultPage,
    summary="Verification results",
)
async def verification_results(
    session: DbSession,
    admin: AdminUser,
    source_id: UUID | None = None,
    check_type: CheckType | None = None,
    status: Annotated[str | None, Query(max_length=32)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> VerificationResultPage:
    """Every recorded check, newest first, narrowed by source, check type
    and/or outcome."""
    results, total = await session.run_sync(
        service.list_verification_results,
        source_id=source_id,
        check_type=check_type,
        status=status,
        page=page,
        per_page=per_page,
    )
    return VerificationResultPage(
        items=[VerificationRead.model_validate(result) for result in results],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.get(
    "/sources/{source_id}/verifications",
    response_model=list[VerificationRead],
    summary="Checks of one source",
)
async def source_verifications(
    source_id: UUID, session: DbSession, admin: AdminUser
) -> list[VerificationRead]:
    """Every check of that source, newest first; 404 when the source is
    unknown."""
    source = await session.run_sync(sources_service.get_source, source_id)
    if source is None:
        raise ApiError(404, "Source not found", code="source_not_found")
    results = await session.run_sync(service.list_source_verifications, source_id)
    return [VerificationRead.model_validate(result) for result in results]
