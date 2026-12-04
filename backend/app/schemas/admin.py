"""Administrator payloads: user accounts, scheduled jobs, application
settings, every API token and the verification queue."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import JobStatus
from app.schemas.auth import TokenRead
from app.schemas.common import InputModel, OrmModel
from app.schemas.source import VerificationRead
from app.schemas.stats import AuditEntry
from app.security.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH


class AdminUserRead(OrmModel):
    """A user account as seen by an administrator."""

    id: UUID
    email: str
    username: str
    display_name: str
    is_active: bool
    is_admin: bool
    totp_enabled: bool
    last_login_at: datetime | None
    created_at: datetime


class AdminUserCreate(InputModel):
    """Payload of ``POST /admin/users``."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
    display_name: str | None = Field(default=None, max_length=128)
    is_admin: bool = False


class AdminUserUpdate(InputModel):
    """Payload of ``PATCH /admin/users/{id}``: every field is optional."""

    display_name: str | None = Field(default=None, max_length=128)
    is_active: bool | None = None
    is_admin: bool | None = None
    password: str | None = Field(
        default=None, min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH
    )


class AdminUserPage(BaseModel):
    """One page of user accounts."""

    items: list[AdminUserRead]
    total: int
    page: int
    per_page: int


class ScheduledJobRead(OrmModel):
    """A recurring job as defined by the worker scheduler."""

    id: UUID
    job_type: str
    schedule_cron: str
    config: dict[str, Any]
    enabled: bool
    last_run_at: datetime | None
    next_run_at: datetime | None
    last_status: str | None


class ScheduledJobUpdate(InputModel):
    """Payload of ``PATCH /admin/jobs/{id}``."""

    enabled: bool | None = None
    schedule_cron: str | None = Field(default=None, max_length=120)


class ScheduledJobPage(BaseModel):
    """One page of recurring jobs."""

    items: list[ScheduledJobRead]
    total: int
    page: int
    per_page: int


class AppSettingsRead(BaseModel):
    """Application settings (``GET /admin/settings``)."""

    hermes_write_enabled: bool


class AppSettingsUpdate(InputModel):
    """Payload of ``PATCH /admin/settings``: only provided keys change."""

    hermes_write_enabled: bool | None = None


class AdminTokenRead(TokenRead):
    """An API token as seen by an administrator: who owns it."""

    user_id: UUID
    user_email: str


class VerificationQueueItem(OrmModel):
    """One queued or running verification job."""

    id: UUID
    job_type: str
    payload: dict[str, Any]
    status: JobStatus
    priority: int
    run_at: datetime
    attempts: int
    max_attempts: int
    last_error: str | None
    created_at: datetime


class VerificationQueuePage(BaseModel):
    """One page of the verification queue."""

    items: list[VerificationQueueItem]
    total: int
    page: int
    per_page: int


class VerificationResultPage(BaseModel):
    """One page of verification results."""

    items: list[VerificationRead]
    total: int
    page: int
    per_page: int


class AuditPage(BaseModel):
    """One page of the audit feed (``GET /changes``)."""

    items: list[AuditEntry]
    total: int
    page: int
    per_page: int
