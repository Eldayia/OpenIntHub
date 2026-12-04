"""Personal note endpoints (``/sources/{id}/notes`` and ``/notes/{id}``)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import DbSession
from app.api.errors import ApiError
from app.schemas.collection import (
    PersonalNoteCreate,
    PersonalNoteRead,
    PersonalNoteUpdate,
)
from app.security.deps import require_scope
from app.security.tokens import AuthContext, Scope
from app.services import notes as service
from app.services import sources as sources_service

router = APIRouter(tags=["notes"], dependencies=[Depends(require_scope(Scope.COLLECTIONS_READ))])
NoteReader = Annotated[AuthContext, Depends(require_scope(Scope.COLLECTIONS_READ))]
NoteWriter = Annotated[AuthContext, Depends(require_scope(Scope.COLLECTIONS_WRITE))]


async def _load_source(session: DbSession, source_id: UUID) -> None:
    """404 unless the source exists (the note list must not answer for
    unknown sources)."""
    source = await session.run_sync(sources_service.get_source, source_id)
    if source is None:
        raise ApiError(404, "Source not found", code="source_not_found")


@router.get(
    "/sources/{source_id}/notes",
    response_model=list[PersonalNoteRead],
    summary="Notes on one source",
)
async def list_source_notes(
    source_id: UUID, session: DbSession, context: NoteReader
) -> list[PersonalNoteRead]:
    """The caller's notes on that source, most recently updated first."""
    await _load_source(session, source_id)
    notes = await session.run_sync(service.list_notes, context.user, source_id=source_id)
    return [PersonalNoteRead.model_validate(note) for note in notes]


@router.post(
    "/sources/{source_id}/notes",
    response_model=PersonalNoteRead,
    status_code=201,
    summary="Write a note on a source",
)
async def create_source_note(
    source_id: UUID, payload: PersonalNoteCreate, context: NoteWriter, session: DbSession
) -> PersonalNoteRead:
    """The note belongs to the caller; ``source_id`` always comes from the
    path, whatever the body says."""
    data = payload.model_copy(update={"source_id": source_id})
    note = await session.run_sync(service.create_note, context.user, data, actor=context)
    return PersonalNoteRead.model_validate(note)


@router.patch("/notes/{note_id}", response_model=PersonalNoteRead, summary="Update a note")
async def update_note(
    note_id: UUID, payload: PersonalNoteUpdate, context: NoteWriter, session: DbSession
) -> PersonalNoteRead:
    """Only the author (or an administrator) may edit a note."""
    note = await session.run_sync(service.get_note, context.user, note_id)
    updated = await session.run_sync(service.update_note, note, payload, actor=context)
    return PersonalNoteRead.model_validate(updated)


@router.delete("/notes/{note_id}", status_code=204, summary="Delete a note")
async def delete_note(note_id: UUID, context: NoteWriter, session: DbSession) -> None:
    """Only the author (or an administrator) may delete a note."""
    note = await session.run_sync(service.get_note, context.user, note_id)
    await session.run_sync(service.delete_note, note, actor=context)
