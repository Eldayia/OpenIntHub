"""Source catalog endpoints (``/sources``)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbSession
from app.api.errors import ApiError
from app.models import Source
from app.schemas.source import (
    RevisionRead,
    SortDirection,
    SourceCreate,
    SourceFilters,
    SourceListItem,
    SourcePage,
    SourceRead,
    SourceSort,
    SourceUpdate,
    VerificationQueued,
)
from app.security.deps import require_scope
from app.security.tokens import AuthContext, Scope
from app.services import sources as service

router = APIRouter(
    prefix="/sources",
    tags=["sources"],
    dependencies=[Depends(require_scope(Scope.SOURCES_READ))],
)
SourceWriter = Annotated[AuthContext, Depends(require_scope(Scope.SOURCES_WRITE))]


async def _load_source(session: AsyncSession, source_id: UUID) -> Source:
    source = await session.run_sync(service.get_source, source_id)
    if source is None:
        raise ApiError(404, "Source not found", code="source_not_found")
    return source


@router.get("", response_model=SourcePage, summary="List sources")
async def list_sources(
    session: DbSession,
    filters: Annotated[SourceFilters, Query()],
    sort: SourceSort = "name",
    direction: Annotated[SortDirection, Query(alias="dir")] = "asc",
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> SourcePage:
    """Archived and ``paid_only`` sources are hidden unless asked for."""
    items, total = await session.run_sync(
        service.list_sources,
        filters,
        page=page,
        per_page=per_page,
        sort=sort,
        direction=direction,
    )
    return SourcePage(
        items=[SourceListItem.model_validate(item) for item in items],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.post("", response_model=SourceRead, status_code=201, summary="Create a source")
async def create_source(
    payload: SourceCreate, context: SourceWriter, session: DbSession
) -> SourceRead:
    """The slug is derived from the name (``-2``, ``-3``... when taken)."""
    source = await session.run_sync(service.create_source, payload, actor=context)
    return SourceRead.model_validate(source)


@router.get("/{source_id}", response_model=SourceRead, summary="One source")
async def get_source(source_id: UUID, session: DbSession) -> SourceRead:
    return SourceRead.model_validate(await _load_source(session, source_id))


@router.patch("/{source_id}", response_model=SourceRead, summary="Update a source")
async def update_source(
    source_id: UUID, payload: SourceUpdate, context: SourceWriter, session: DbSession
) -> SourceRead:
    """Every change is snapshotted as a new revision and flags the row
    ``user_modified`` (the seed loader then leaves it alone)."""
    source = await _load_source(session, source_id)
    updated = await session.run_sync(service.update_source, source, payload, actor=context)
    return SourceRead.model_validate(updated)


@router.post("/{source_id}/archive", response_model=SourceRead, summary="Archive a source")
async def archive_source(source_id: UUID, context: SourceWriter, session: DbSession) -> SourceRead:
    """Hides the source from default listings (unarchive with
    ``PATCH {"is_archived": false}``)."""
    source = await _load_source(session, source_id)
    archived = await session.run_sync(service.archive_source, source, actor=context)
    return SourceRead.model_validate(archived)


@router.get("/{source_id}/history", response_model=list[RevisionRead], summary="Revisions")
async def source_history(source_id: UUID, session: DbSession) -> list[RevisionRead]:
    source = await _load_source(session, source_id)
    revisions = await session.run_sync(service.list_revisions, source)
    return [RevisionRead.model_validate(revision) for revision in revisions]


@router.post(
    "/{source_id}/revert/{revision_id}", response_model=SourceRead, summary="Revert to a revision"
)
async def revert_source(
    source_id: UUID, revision_id: UUID, context: SourceWriter, session: DbSession
) -> SourceRead:
    """Restores a snapshot; the revert itself is recorded as a new revision."""
    source = await _load_source(session, source_id)
    revision = await session.run_sync(service.get_revision, source, revision_id)
    if revision is None:
        raise ApiError(404, "Revision not found for this source", code="revision_not_found")
    reverted = await session.run_sync(service.revert_source, source, revision, actor=context)
    return SourceRead.model_validate(reverted)


@router.post(
    "/{source_id}/verify",
    response_model=VerificationQueued,
    status_code=202,
    summary="Queue an HTTP verification",
)
async def verify_source(
    source_id: UUID, context: SourceWriter, session: DbSession
) -> VerificationQueued:
    """Enqueues a ``verify_http`` job for the worker (202, nothing is checked
    synchronously)."""
    source = await _load_source(session, source_id)
    job = await session.run_sync(service.enqueue_verification, source)
    return VerificationQueued(job_id=job.id, source_id=source.id)
