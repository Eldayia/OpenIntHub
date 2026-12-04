"""Administrator services: user accounts, scheduled jobs, application
settings, every API token, the audit feed and the verification queue.

The only actor-dependent rule (an administrator may not deactivate their
own account) is re-checked here rather than in the router, together with
the invariant that one active administrator always remains.

Application settings live in one ``AppSetting`` row (key ``app``) merged
over the environment defaults; the merge is redone on every call, never
cached, so a changed row applies to the next request.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from croniter import croniter
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.errors import ApiError
from app.models import (
    ApiToken,
    AppSetting,
    AuditLog,
    CheckType,
    JobQueue,
    JobStatus,
    ScheduledJob,
    SourceVerification,
    User,
)
from app.schemas.admin import (
    AdminTokenRead,
    AdminUserCreate,
    AdminUserUpdate,
    AppSettingsUpdate,
    ScheduledJobUpdate,
)
from app.schemas.auth import TokenRead
from app.schemas.stats import AuditEntry
from app.security.audit import record_audit
from app.security.passwords import hash_password
from app.security.tokens import AuthContext
from app.services.users import create_user
from app.workers.scheduler import next_run_at

__all__ = [
    "admin_token_payload",
    "audit_entry",
    "create_admin_user",
    "get_scheduled_job",
    "get_user",
    "list_all_tokens",
    "list_audit",
    "list_scheduled_jobs",
    "list_users",
    "list_verification_queue",
    "list_verification_results",
    "list_source_verifications",
    "read_app_settings",
    "revoke_any_token",
    "update_app_settings",
    "update_scheduled_job",
    "update_user",
]

# --------------------------------------------------------------------------
# User accounts
# --------------------------------------------------------------------------


def list_users(session: Session, *, page: int = 1, per_page: int = 25) -> tuple[list[User], int]:
    """Every account, oldest first."""
    total: int = session.scalar(select(func.count()).select_from(User)) or 0
    stmt = (
        select(User)
        .order_by(User.created_at, User.email)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    users: list[User] = list(session.scalars(stmt))
    return users, total


def get_user(session: Session, user_id: UUID) -> User:
    user: User | None = session.get(User, user_id)
    if user is None:
        raise ApiError(404, "User not found", code="user_not_found")
    return user


def create_admin_user(session: Session, data: AdminUserCreate, *, actor: AuthContext) -> User:
    """Create an account; the email must be free (409 ``email_taken``)."""
    try:
        user = create_user(
            session,
            email=data.email,
            password=data.password,
            display_name=data.display_name,
            is_admin=data.is_admin,
        )
    except ValueError as exc:
        raise ApiError(422, str(exc), code="validation_error") from None
    record_audit(
        session,
        "admin.user_create",
        actor=actor,
        entity_type="user",
        entity_id=str(user.id),
        details={"email": user.email, "is_admin": user.is_admin},
    )
    return user


def _active_admin_count(session: Session) -> int:
    """Accounts that are both administrators and active."""
    stmt = (
        select(func.count())
        .select_from(User)
        .where(User.is_admin.is_(True), User.is_active.is_(True))
    )
    return int(session.scalar(stmt) or 0)


def update_user(session: Session, user: User, data: AdminUserUpdate, *, actor: AuthContext) -> User:
    """Update an account; an administrator cannot deactivate themselves and
    the last active administrator cannot be demoted or deactivated."""
    changes = data.model_dump(exclude_unset=True)
    if changes.get("is_active") is False and user.id == actor.user.id:
        raise ApiError(422, "You cannot deactivate your own account", code="cannot_deactivate_self")
    strips_admin = changes.get("is_admin") is False or changes.get("is_active") is False
    if strips_admin and user.is_admin and user.is_active and _active_admin_count(session) == 1:
        raise ApiError(
            422, "The last active administrator cannot be demoted or deactivated", code="last_admin"
        )
    password = changes.pop("password", None)
    for key, value in changes.items():
        if value is None and not User.__table__.columns[key].nullable:
            raise ApiError(422, f"'{key}' cannot be null", code="validation_error")
        setattr(user, key, value)
    if password is not None:
        user.password_hash = hash_password(password)
    if not changes and password is None:
        return user
    session.flush()
    details = dict(sorted(changes.items()))
    if password is not None:
        details["password"] = "changed"
    record_audit(
        session,
        "admin.user_update",
        actor=actor,
        entity_type="user",
        entity_id=str(user.id),
        details=details,
    )
    return user


# --------------------------------------------------------------------------
# Scheduled jobs
# --------------------------------------------------------------------------


def list_scheduled_jobs(
    session: Session, *, page: int = 1, per_page: int = 25
) -> tuple[list[ScheduledJob], int]:
    """Every recurring job, by job type."""
    total: int = session.scalar(select(func.count()).select_from(ScheduledJob)) or 0
    stmt = (
        select(ScheduledJob)
        .order_by(ScheduledJob.job_type)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    jobs: list[ScheduledJob] = list(session.scalars(stmt))
    return jobs, total


def get_scheduled_job(session: Session, job_id: UUID) -> ScheduledJob:
    job: ScheduledJob | None = session.get(ScheduledJob, job_id)
    if job is None:
        raise ApiError(404, "Scheduled job not found", code="scheduled_job_not_found")
    return job


def validate_cron(cron: str) -> None:
    """Raise 422 ``invalid_cron`` when ``cron`` is not a valid crontab."""
    try:
        croniter(cron, datetime.now(UTC))
    except (TypeError, ValueError, KeyError) as exc:
        raise ApiError(422, f"Invalid cron expression: {cron!r}", code="invalid_cron") from exc


def update_scheduled_job(
    session: Session,
    job: ScheduledJob,
    data: ScheduledJobUpdate,
    *,
    actor: AuthContext,
    now: datetime | None = None,
) -> ScheduledJob:
    """Toggle a schedule and/or change its crontab; the next fire time is
    recomputed from a valid new cron."""
    changes = data.model_dump(exclude_unset=True)
    cron = changes.pop("schedule_cron", None)
    if cron is not None:
        validate_cron(cron)
        job.schedule_cron = cron
        job.next_run_at = next_run_at(cron, now or datetime.now(UTC))
    if "enabled" in changes:
        job.enabled = bool(changes["enabled"])
    if cron is None and "enabled" not in changes:
        return job
    session.flush()
    record_audit(
        session,
        "admin.job_update",
        actor=actor,
        entity_type="scheduled_job",
        entity_id=str(job.id),
        details={
            "job_type": job.job_type,
            "enabled": job.enabled,
            "schedule_cron": job.schedule_cron,
        },
    )
    return job


# --------------------------------------------------------------------------
# Application settings
# --------------------------------------------------------------------------

_SETTING_KEY = "app"
_FALSY = {"0", "false", "no", "off"}


def _hermes_default() -> bool:
    raw = os.environ.get("OPENINT_HERMES_WRITE_ENABLED", "1").strip().lower()
    return raw not in _FALSY


def _setting_defaults() -> dict[str, Any]:
    return {"hermes_write_enabled": _hermes_default()}


def read_app_settings(session: Session) -> dict[str, Any]:
    """The ``app`` namespace as stored, merged over the environment defaults.
    Read on every call so an edit applies to the next request."""
    row: AppSetting | None = session.get(AppSetting, _SETTING_KEY)
    stored = dict(row.value) if row is not None else {}
    return {**_setting_defaults(), **stored}


def update_app_settings(
    session: Session, data: AppSettingsUpdate, *, actor: AuthContext
) -> dict[str, Any]:
    """Merge the provided keys into the ``app`` namespace; returns the
    effective settings."""
    changes = data.model_dump(exclude_unset=True)
    if changes:
        row = session.get(AppSetting, _SETTING_KEY)
        if row is None:
            row = AppSetting(key=_SETTING_KEY, value={})
            session.add(row)
        value = dict(row.value)
        value.update(changes)
        row.value = value
        session.flush()
        record_audit(
            session,
            "admin.settings_update",
            actor=actor,
            entity_type="app_setting",
            entity_id=_SETTING_KEY,
            details={"fields": sorted(changes)},
        )
    return read_app_settings(session)


# --------------------------------------------------------------------------
# API tokens (every user's)
# --------------------------------------------------------------------------


def list_all_tokens(session: Session) -> list[ApiToken]:
    """Every token of every user, oldest first."""
    return list(
        session.scalars(
            select(ApiToken)
            .options(selectinload(ApiToken.user))
            .order_by(ApiToken.created_at, ApiToken.prefix)
        )
    )


def admin_token_payload(token: ApiToken) -> AdminTokenRead:
    """``AdminTokenRead`` with the owner's email (not an ORM attribute)."""
    return AdminTokenRead(
        **TokenRead.model_validate(token).model_dump(),
        user_id=token.user_id,
        user_email=token.user.email,
    )


def revoke_any_token(
    session: Session, token_id: UUID, *, actor: AuthContext, now: datetime | None = None
) -> ApiToken:
    """Revoke any user's token (idempotent); 404 when it does not exist."""
    token: ApiToken | None = session.get(ApiToken, token_id)
    if token is None:
        raise ApiError(404, "API token not found", code="token_not_found")
    if token.revoked_at is None:
        token.revoked_at = now or datetime.now(UTC)
        session.flush()
    record_audit(
        session,
        "admin.token_revoke",
        actor=actor,
        entity_type="api_token",
        entity_id=str(token.id),
        details={"name": token.name, "owner_id": str(token.user_id)},
    )
    return token


# --------------------------------------------------------------------------
# Audit feed
# --------------------------------------------------------------------------


def audit_entry(log: AuditLog) -> AuditEntry:
    """``AuditEntry`` built from a row (with the acting user's email)."""
    return AuditEntry(
        id=log.id,
        action=log.action,
        entity_type=log.entity_type,
        entity_id=log.entity_id,
        details=dict(log.details),
        ip=log.ip,
        user_email=log.user.email if log.user is not None else None,
        created_at=log.created_at,
    )


def list_audit(
    session: Session,
    *,
    entity_type: str | None = None,
    action: str | None = None,
    page: int = 1,
    per_page: int = 25,
) -> tuple[list[AuditEntry], int]:
    """The audit trail, newest first, optionally narrowed to one entity type
    and/or one action."""
    conditions: list[Any] = []
    if entity_type is not None:
        conditions.append(AuditLog.entity_type == entity_type)
    if action is not None:
        conditions.append(AuditLog.action == action)
    total: int = session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    stmt = (
        select(AuditLog)
        .options(selectinload(AuditLog.user))
        .where(*conditions)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    entries = [audit_entry(log) for log in session.scalars(stmt)]
    return entries, total


# --------------------------------------------------------------------------
# Verification queue and results
# --------------------------------------------------------------------------


def list_verification_queue(
    session: Session, *, page: int = 1, per_page: int = 25
) -> tuple[list[JobQueue], int]:
    """Queued or running verification jobs, in claim order."""
    conditions = [
        JobQueue.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
        JobQueue.job_type.startswith("verify_"),
    ]
    total: int = session.scalar(select(func.count()).select_from(JobQueue).where(*conditions)) or 0
    stmt = (
        select(JobQueue)
        .where(*conditions)
        .order_by(JobQueue.priority, JobQueue.run_at)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    jobs: list[JobQueue] = list(session.scalars(stmt))
    return jobs, total


def list_verification_results(
    session: Session,
    *,
    source_id: UUID | None = None,
    check_type: CheckType | None = None,
    status: str | None = None,
    page: int = 1,
    per_page: int = 25,
) -> tuple[list[SourceVerification], int]:
    """Verification checks, newest first, narrowed by source, check type
    and/or outcome."""
    conditions: list[Any] = []
    if source_id is not None:
        conditions.append(SourceVerification.source_id == source_id)
    if check_type is not None:
        conditions.append(SourceVerification.check_type == check_type)
    if status is not None:
        conditions.append(SourceVerification.status == status)
    total: int = (
        session.scalar(select(func.count()).select_from(SourceVerification).where(*conditions)) or 0
    )
    stmt = (
        select(SourceVerification)
        .where(*conditions)
        .order_by(SourceVerification.checked_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    results: list[SourceVerification] = list(session.scalars(stmt))
    return results, total


def list_source_verifications(session: Session, source_id: UUID) -> list[SourceVerification]:
    """Every check of one source, newest first."""
    return list(
        session.scalars(
            select(SourceVerification)
            .where(SourceVerification.source_id == source_id)
            .order_by(SourceVerification.checked_at.desc())
        )
    )
