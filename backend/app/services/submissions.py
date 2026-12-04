"""Source submissions: suggestion intake with duplicate detection, listing
(administrators see everything, other users only their own) and the review.

Approval dispatches on ``payload['kind']``, the tag the MCP write tools put on
every submission they create (the REST intake and the browser extension set
none, which means ``source``):

- ``source``: create the source (``materialize_source``) with its first
  revision;
- ``update``: apply one editable field on the targeted source, exactly as an
  administrator's edit (revision, audit row, ``user_modified``);
- ``category``: create the category, optionally nested;
- ``note`` / ``evidence``: write a note for the reviewing administrator on
  the targeted source, unless it renders to more than ``REVIEW_NOTE_MAX_CHARS``
  characters;
- ``broken``: flag the targeted source ``temporarily_unavailable``.

Any other kind answers 422, as does a payload missing the keys its kind
needs or holding a value that cannot be applied as-is (``invalid_submission``,
the message names the key). Everything runs in the caller's transaction: a
refusal leaves the submission pending and writes nothing. Rejecting records
the reason whatever the kind.

The submitter is tracked in ``payload['submitter_id']`` (the row has no
submitter column) and duplicates in ``payload['duplicate_of']``.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import (
    AvailabilityStatus,
    Category,
    DiscoveryOrigin,
    PersonalNote,
    Source,
    SourceSubmission,
    SubmissionStatus,
    User,
)
from app.schemas.category import CategoryCreate
from app.schemas.collection import PersonalNoteCreate
from app.schemas.source import SourceUpdate
from app.schemas.submission import SubmissionCreate, SubmissionReviewAction
from app.security.audit import record_audit
from app.security.tokens import AuthContext
from app.services.categories import create_category
from app.services.imports import find_duplicate, materialize_source, normalize_url
from app.services.notes import create_note
from app.services.sources import EDITABLE_FIELDS, update_source, write_revision

__all__ = [
    "approve_submission",
    "create_submission",
    "get_submission",
    "list_submissions",
    "reject_submission",
    "review_submission",
]

# Largest content of the note written on approval of a ``note`` or ``evidence``
# submission, in characters: an MCP caller can carry up to the 1 MiB request
# body in a payload, which must not land in a ``PersonalNote`` as-is.
REVIEW_NOTE_MAX_CHARS = 32_000


def create_submission(
    session: Session, data: SubmissionCreate, *, actor: AuthContext
) -> SourceSubmission:
    """Record one suggestion. When a catalog source already lives at the
    normalized URL, ``payload['duplicate_of']`` carries its id (the
    submission is still created: the reviewer decides)."""
    duplicate = find_duplicate(session, data.url)
    payload: dict[str, Any] = {"submitter_id": str(actor.user.id)}
    if data.category_slug is not None:
        payload["category_slug"] = data.category_slug
    if data.tags:
        payload["tags"] = list(data.tags)
    if duplicate is not None:
        payload["duplicate_of"] = str(duplicate.id)
    submission = SourceSubmission(url=data.url, name=data.name, payload=payload, notes=data.notes)
    session.add(submission)
    session.flush()
    details: dict[str, Any] = {"url": data.url, "normalized_url": normalize_url(data.url)}
    if duplicate is not None:
        details["duplicate_of"] = str(duplicate.id)
    record_audit(
        session,
        "submission.create",
        actor=actor,
        entity_type="submission",
        entity_id=str(submission.id),
        details=details,
    )
    return submission


def list_submissions(
    session: Session,
    user: User,
    *,
    status: SubmissionStatus | None = None,
    page: int = 1,
    per_page: int = 25,
) -> tuple[list[SourceSubmission], int]:
    """Administrators see every submission; other users only those their
    token or session created (matched on ``payload['submitter_id']``)."""
    conditions: list[Any] = []
    if status is not None:
        conditions.append(SourceSubmission.status == status)
    if not user.is_admin:
        conditions.append(SourceSubmission.payload.op("->>")("submitter_id") == str(user.id))
    total: int = (
        session.scalar(select(func.count()).select_from(SourceSubmission).where(*conditions)) or 0
    )
    stmt = (
        select(SourceSubmission)
        .where(*conditions)
        .order_by(SourceSubmission.created_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    items: list[SourceSubmission] = list(session.scalars(stmt))
    return items, total


def get_submission(session: Session, user: User, submission_id: UUID) -> SourceSubmission:
    """One submission; other users' submissions answer 404."""
    submission = session.get(SourceSubmission, submission_id)
    if submission is None or (
        not user.is_admin and submission.payload.get("submitter_id") != str(user.id)
    ):
        raise ApiError(404, "Submission not found", code="submission_not_found")
    return submission


def _ensure_pending(submission: SourceSubmission) -> None:
    if submission.status is not SubmissionStatus.PENDING:
        raise ApiError(
            409, "Submission has already been reviewed", code="submission_already_reviewed"
        )


def _name_from_url(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host.removeprefix("www.") or url


def _validation_error(exc: ValidationError) -> RequestValidationError:
    """A pydantic failure on a submission payload, shaped like a request that
    failed validation (``validation_error_handler`` renders it)."""
    return RequestValidationError(exc.errors(include_url=False))


def _invalid_submission(key: str, problem: str) -> ApiError:
    """A payload that cannot be applied as-is: 422 naming the offending key,
    nothing is written."""
    return ApiError(422, f"Invalid submission: {key!r} {problem}", code="invalid_submission")


def _target_source(session: Session, payload: dict[str, Any]) -> Source:
    """The source a submission acts on (``payload['source_id']``): a payload
    that never names it, or names it with anything but a string, is malformed
    (422), while a malformed id and a deleted row answer 409 (a 404 would
    read as "submission not found" on the review endpoints)."""
    if "source_id" not in payload:
        raise _invalid_submission("source_id", "is missing")
    raw = payload["source_id"]
    if not isinstance(raw, str):
        raise _invalid_submission("source_id", "must be a UUID string")
    try:
        source_id: UUID | None = UUID(raw)
    except ValueError:
        source_id = None
    source = session.get(Source, source_id) if source_id is not None else None
    if source is None:
        raise ApiError(409, "Source not found", code="source_not_found")
    return source


def _applied(source: Source, **details: Any) -> tuple[UUID, dict[str, Any]]:
    """``(source_id, audit details)`` for a kind that created or changed ``source``."""
    return source.id, {"source_id": str(source.id), "slug": source.slug, **details}


def _approve_source(
    session: Session, submission: SourceSubmission, actor: AuthContext
) -> tuple[UUID, dict[str, Any]]:
    """New source proposal: ``materialize_source`` writes the first revision."""
    data: dict[str, Any] = {
        "url": submission.url,
        "name": submission.name or _name_from_url(submission.url),
    }
    category_slug = submission.payload.get("category_slug")
    if isinstance(category_slug, str) and category_slug:
        data["categories"] = [category_slug]
    tags = submission.payload.get("tags")
    if isinstance(tags, list) and tags:
        data["tags"] = [str(tag) for tag in tags]
    source = materialize_source(session, data, actor=actor, origin=DiscoveryOrigin.MANUAL)
    return _applied(source)


def _approve_update(
    session: Session, submission: SourceSubmission, actor: AuthContext
) -> tuple[UUID, dict[str, Any]]:
    """One editable field applied as the administrator's own edit:
    ``update_source`` snapshots the revision and audits it."""
    payload = submission.payload
    source = _target_source(session, payload)
    for key in ("field", "value"):
        if key not in payload:
            raise _invalid_submission(key, "is missing")
    field = payload["field"]
    if field not in EDITABLE_FIELDS:
        raise ApiError(422, f"Unsupported field: {field!r}", code="unsupported_field")
    try:
        data = SourceUpdate.model_validate({field: payload["value"]})
    except ValidationError as exc:
        raise _validation_error(exc) from exc
    update_source(session, source, data, actor=actor)
    return _applied(source, field=field)


def _category_parent_id(session: Session, payload: dict[str, Any]) -> Any:
    """Parent of a ``category`` submission: the category whose slug is
    ``parent_slug``, else the ``parent_id`` the tool recorded (a stale id
    gets ``create_category``'s own 404)."""
    parent_slug = payload.get("parent_slug")
    if isinstance(parent_slug, str) and parent_slug:
        parent_id = session.scalar(select(Category.id).where(Category.slug == parent_slug))
        if parent_id is not None:
            return parent_id
    return payload.get("parent_id")


def _approve_category(
    session: Session, submission: SourceSubmission, actor: AuthContext
) -> tuple[UUID | None, dict[str, Any]]:
    payload = submission.payload
    slug = payload.get("slug")
    if not isinstance(slug, str) or not slug:
        raise _invalid_submission("slug", "must be a non-empty string")
    try:
        data = CategoryCreate.model_validate(
            {
                "slug": slug,
                "name": submission.name or slug,
                "parent_id": _category_parent_id(session, payload),
            }
        )
    except ValidationError as exc:
        raise _validation_error(exc) from exc
    # A taken slug keeps the service's own 409 ``slug_taken``: the
    # administrator rejects the suggestion instead.
    category = create_category(session, data, actor=actor)
    return None, {"slug": category.slug, "name": category.name}


def _write_review_note(
    session: Session, source: Source, content: Any, *, actor: AuthContext
) -> PersonalNote:
    """A note for the reviewing administrator. ``is_private=False`` means
    visible to every administrator, which is what public means here."""
    try:
        data = PersonalNoteCreate(
            source_id=source.id, title="Note Hermes", content=content, is_private=False
        )
    except ValidationError as exc:
        raise _validation_error(exc) from exc
    return create_note(session, actor.user, data, actor=actor)


def _approve_note(
    session: Session, submission: SourceSubmission, actor: AuthContext
) -> tuple[UUID, dict[str, Any]]:
    payload = submission.payload
    source = _target_source(session, payload)
    note = payload.get("note")
    if not isinstance(note, str) or not note.strip():
        raise _invalid_submission("note", "must be a non-empty string")
    if len(note) > REVIEW_NOTE_MAX_CHARS:
        raise _invalid_submission("note", f"is longer than {REVIEW_NOTE_MAX_CHARS} characters")
    written = _write_review_note(session, source, note, actor=actor)
    return _applied(source, note_id=str(written.id))


def _approve_evidence(
    session: Session, submission: SourceSubmission, actor: AuthContext
) -> tuple[UUID, dict[str, Any]]:
    payload = submission.payload
    source = _target_source(session, payload)
    evidence = payload.get("evidence")
    if not isinstance(evidence, dict):
        raise _invalid_submission("evidence", "must be an object")
    comment = payload.get("note")
    rendered = json.dumps(evidence, indent=2, ensure_ascii=False)
    content = f"{comment}\n\n{rendered}" if isinstance(comment, str) and comment else rendered
    if len(content) > REVIEW_NOTE_MAX_CHARS:
        raise _invalid_submission(
            "evidence", f"renders to more than {REVIEW_NOTE_MAX_CHARS} characters"
        )
    note = _write_review_note(session, source, content, actor=actor)
    return _applied(source, note_id=str(note.id))


def _approve_broken(
    session: Session, submission: SourceSubmission, actor: AuthContext
) -> tuple[UUID, dict[str, Any]]:
    """The report is confirmed: the source is flagged (a revision records it)
    but neither archived nor marked ``user_modified``."""
    source = _target_source(session, submission.payload)
    source.availability_status = AvailabilityStatus.TEMPORARILY_UNAVAILABLE
    session.flush()
    write_revision(session, source, actor=actor, reason="broken source confirmed on review")
    return _applied(source, availability_status=source.availability_status.value)


type _Approver = Callable[
    [Session, SourceSubmission, AuthContext], tuple[UUID | None, dict[str, Any]]
]

_APPROVERS: dict[str, _Approver] = {
    "source": _approve_source,
    "update": _approve_update,
    "category": _approve_category,
    "note": _approve_note,
    "evidence": _approve_evidence,
    "broken": _approve_broken,
}


def approve_submission(
    session: Session,
    submission: SourceSubmission,
    *,
    actor: AuthContext,
    now: datetime | None = None,
) -> SourceSubmission:
    """Apply the submission according to its kind (see the module docstring),
    link the created or changed source on it and mark it approved."""
    _ensure_pending(submission)
    kind = submission.payload.get("kind", "source")
    approver = _APPROVERS.get(kind) if isinstance(kind, str) else None
    if approver is None:
        raise ApiError(
            422, f"Unsupported submission kind: {kind!r}", code="unsupported_submission_kind"
        )
    source_id, details = approver(session, submission, actor)
    submission.status = SubmissionStatus.APPROVED
    submission.reviewer_id = actor.user.id
    submission.reviewed_at = now or datetime.now(UTC)
    submission.source_id = source_id
    session.flush()
    record_audit(
        session,
        "submission.approve",
        actor=actor,
        entity_type="submission",
        entity_id=str(submission.id),
        details={"kind": kind, **details},
    )
    return submission


def reject_submission(
    session: Session,
    submission: SourceSubmission,
    reason: str | None,
    *,
    actor: AuthContext,
    now: datetime | None = None,
) -> SourceSubmission:
    _ensure_pending(submission)
    submission.status = SubmissionStatus.REJECTED
    submission.rejection_reason = reason
    submission.reviewer_id = actor.user.id
    submission.reviewed_at = now or datetime.now(UTC)
    session.flush()
    record_audit(
        session,
        "submission.reject",
        actor=actor,
        entity_type="submission",
        entity_id=str(submission.id),
        details={"reason": reason or ""},
    )
    return submission


def review_submission(
    session: Session,
    submission: SourceSubmission,
    action: SubmissionReviewAction,
    *,
    actor: AuthContext,
) -> SourceSubmission:
    """``POST /submissions/{id}/review``: the approve / reject alias."""
    if action.action == "approve":
        return approve_submission(session, submission, actor=actor)
    return reject_submission(session, submission, action.reason, actor=actor)
