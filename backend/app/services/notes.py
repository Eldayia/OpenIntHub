"""Personal notes: private by default, visible to their owner and to
administrators.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import PersonalNote, Source, User, Workflow
from app.schemas.collection import PersonalNoteCreate, PersonalNoteUpdate
from app.security.audit import record_audit
from app.security.tokens import AuthContext

__all__ = ["create_note", "delete_note", "get_note", "list_notes", "update_note"]


def list_notes(
    session: Session,
    user: User,
    *,
    source_id: UUID | None = None,
    workflow_id: UUID | None = None,
    include_all: bool = False,
) -> list[PersonalNote]:
    """The caller's notes; an administrator may ask for every user's notes
    with ``include_all``."""
    conditions: list[Any] = []
    if not (include_all and user.is_admin):
        conditions.append(PersonalNote.user_id == user.id)
    if source_id is not None:
        conditions.append(PersonalNote.source_id == source_id)
    if workflow_id is not None:
        conditions.append(PersonalNote.workflow_id == workflow_id)
    stmt = (
        select(PersonalNote)
        .where(*conditions)
        .order_by(PersonalNote.updated_at.desc(), PersonalNote.created_at.desc())
    )
    notes: list[PersonalNote] = list(session.scalars(stmt))
    return notes


def get_note(session: Session, user: User, note_id: UUID) -> PersonalNote:
    """A note the user may read: their own, or any one when they are an
    administrator. Other users' notes answer 404 (their existence is
    nobody else's business)."""
    note = session.get(PersonalNote, note_id)
    if note is None or (note.user_id != user.id and not user.is_admin):
        raise ApiError(404, "Note not found", code="note_not_found")
    return note


def _check_note_targets(session: Session, data: PersonalNoteCreate | PersonalNoteUpdate) -> None:
    if data.source_id is not None and session.get(Source, data.source_id) is None:
        raise ApiError(404, "Source not found", code="source_not_found")
    if data.workflow_id is not None and session.get(Workflow, data.workflow_id) is None:
        raise ApiError(404, "Workflow not found", code="workflow_not_found")


def create_note(
    session: Session, user: User, data: PersonalNoteCreate, *, actor: AuthContext
) -> PersonalNote:
    _check_note_targets(session, data)
    note = PersonalNote(
        user_id=user.id,
        source_id=data.source_id,
        workflow_id=data.workflow_id,
        title=data.title,
        content=data.content,
        is_private=data.is_private,
    )
    session.add(note)
    session.flush()
    record_audit(
        session,
        "note.create",
        actor=actor,
        entity_type="personal_note",
        entity_id=str(note.id),
        details={"title": note.title},
    )
    return note


def update_note(
    session: Session, note: PersonalNote, data: PersonalNoteUpdate, *, actor: AuthContext
) -> PersonalNote:
    _check_note_targets(session, data)
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        return note
    for key, value in changes.items():
        if value is None and not PersonalNote.__table__.columns[key].nullable:
            raise ApiError(422, f"'{key}' cannot be null", code="validation_error")
        setattr(note, key, value)
    session.flush()
    # ``flush`` expires ``updated_at`` (server-side ``onupdate``); reload it
    # before the response reads it outside the ``run_sync`` greenlet.
    session.refresh(note)
    record_audit(
        session,
        "note.update",
        actor=actor,
        entity_type="personal_note",
        entity_id=str(note.id),
        details={"fields": sorted(changes)},
    )
    return note


def delete_note(session: Session, note: PersonalNote, *, actor: AuthContext) -> None:
    note_id = str(note.id)
    session.delete(note)
    session.flush()
    record_audit(
        session,
        "note.delete",
        actor=actor,
        entity_type="personal_note",
        entity_id=note_id,
        details={},
    )
