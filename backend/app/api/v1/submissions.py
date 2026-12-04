"""Source submission endpoints (``/submissions``)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.models import SubmissionStatus
from app.schemas.source import SubmissionRead
from app.schemas.submission import (
    SubmissionCreate,
    SubmissionPage,
    SubmissionReject,
    SubmissionReviewAction,
)
from app.security.deps import AdminUser, require_scope
from app.security.tokens import AuthContext, Scope
from app.services import submissions as service

# Router-wide dependencies would apply to every route alike; scopes are
# declared per route instead so a submissions:write-only token can POST
# (``SubmissionWriter``) without also carrying submissions:read.
router = APIRouter(prefix="/submissions", tags=["submissions"])
SubmissionReader = Annotated[AuthContext, Depends(require_scope(Scope.SUBMISSIONS_READ))]
SubmissionWriter = Annotated[AuthContext, Depends(require_scope(Scope.SUBMISSIONS_WRITE))]


@router.get("", response_model=SubmissionPage, summary="List submissions")
async def list_submissions(
    session: DbSession,
    context: SubmissionReader,
    status: SubmissionStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> SubmissionPage:
    """Administrators see every submission; other users only their own."""
    items, total = await session.run_sync(
        service.list_submissions,
        context.user,
        status=status,
        page=page,
        per_page=per_page,
    )
    return SubmissionPage(
        items=[SubmissionRead.model_validate(item) for item in items],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.post("", response_model=SubmissionRead, status_code=201, summary="Suggest a source")
async def create_submission(
    payload: SubmissionCreate, context: SubmissionWriter, session: DbSession
) -> SubmissionRead:
    """Records the suggestion. When a catalog source already lives at the
    normalized URL, ``payload['duplicate_of']`` carries its id; the
    submission is still created (the reviewer decides)."""
    submission = await session.run_sync(service.create_submission, payload, actor=context)
    return SubmissionRead.model_validate(submission)


@router.get("/{submission_id}", response_model=SubmissionRead, summary="One submission")
async def get_submission(
    submission_id: UUID, session: DbSession, context: SubmissionReader
) -> SubmissionRead:
    """Other users' submissions answer 404."""
    submission = await session.run_sync(service.get_submission, context.user, submission_id)
    return SubmissionRead.model_validate(submission)


@router.post(
    "/{submission_id}/approve", response_model=SubmissionRead, summary="Approve a submission"
)
async def approve_submission(
    submission_id: UUID, admin: AdminUser, session: DbSession
) -> SubmissionRead:
    """Administrator only: applies the submission per its ``kind`` (a
    ``source`` proposal creates the source with its first revision, an
    ``update`` applies the suggested field on its target, a ``category``
    suggestion creates the category, ``note`` and ``evidence`` write a note
    for the reviewer on the target, ``broken`` flags it
    ``temporarily_unavailable``), links the created or changed source on the
    submission and records the review."""
    submission = await session.run_sync(service.get_submission, admin.user, submission_id)
    reviewed = await session.run_sync(service.approve_submission, submission, actor=admin)
    return SubmissionRead.model_validate(reviewed)


@router.post(
    "/{submission_id}/reject", response_model=SubmissionRead, summary="Reject a submission"
)
async def reject_submission(
    submission_id: UUID,
    admin: AdminUser,
    session: DbSession,
    payload: SubmissionReject | None = None,
) -> SubmissionRead:
    """Administrator only; the optional ``reason`` is kept on the row."""
    submission = await session.run_sync(service.get_submission, admin.user, submission_id)
    reason = payload.reason if payload is not None else None
    reviewed = await session.run_sync(service.reject_submission, submission, reason, actor=admin)
    return SubmissionRead.model_validate(reviewed)


@router.post(
    "/{submission_id}/review", response_model=SubmissionRead, summary="Review a submission"
)
async def review_submission(
    submission_id: UUID,
    payload: SubmissionReviewAction,
    admin: AdminUser,
    session: DbSession,
) -> SubmissionRead:
    """Administrator only: the approve / reject alias driven by
    ``{"action": "approve" | "reject"}``."""
    submission = await session.run_sync(service.get_submission, admin.user, submission_id)
    reviewed = await session.run_sync(service.review_submission, submission, payload, actor=admin)
    return SubmissionRead.model_validate(reviewed)
