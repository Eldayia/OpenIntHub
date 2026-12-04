"""Source submissions: suggestion intake with duplicate detection, listing
(administrators see everything, other users only their own) and the review
(decision: approve creates the source, reject records the reason).

The submitter is tracked in ``payload['submitter_id']`` (the row has no
submitter column) and duplicates in ``payload['duplicate_of']``.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import DiscoveryOrigin, SourceSubmission, SubmissionStatus, User
from app.schemas.submission import SubmissionCreate, SubmissionReviewAction
from app.security.audit import record_audit
from app.security.tokens import AuthContext
from app.services.imports import find_duplicate, materialize_source, normalize_url

__all__ = [
    "approve_submission",
    "create_submission",
    "get_submission",
    "list_submissions",
    "reject_submission",
    "review_submission",
]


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


def approve_submission(
    session: Session,
    submission: SourceSubmission,
    *,
    actor: AuthContext,
    now: datetime | None = None,
) -> SourceSubmission:
    """Create the source (``materialize_source``), snapshot the first
    revision, link it on the submission and mark it approved."""
    _ensure_pending(submission)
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
    submission.status = SubmissionStatus.APPROVED
    submission.reviewer_id = actor.user.id
    submission.reviewed_at = now or datetime.now(UTC)
    submission.source_id = source.id
    session.flush()
    record_audit(
        session,
        "submission.approve",
        actor=actor,
        entity_type="submission",
        entity_id=str(submission.id),
        details={"source_id": str(source.id), "slug": source.slug},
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
