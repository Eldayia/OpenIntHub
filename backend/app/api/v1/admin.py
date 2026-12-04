"""Administrator endpoints (``/admin``): users, scheduled jobs, application
settings and every API token."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.schemas.admin import (
    AdminTokenRead,
    AdminUserCreate,
    AdminUserPage,
    AdminUserRead,
    AdminUserUpdate,
    AppSettingsRead,
    AppSettingsUpdate,
    ScheduledJobPage,
    ScheduledJobRead,
    ScheduledJobUpdate,
)
from app.security.deps import AdminUser, require_admin
from app.services import admin as service

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/users", response_model=AdminUserPage, summary="List user accounts")
async def list_users(
    session: DbSession,
    admin: AdminUser,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AdminUserPage:
    """Every account, oldest first."""
    users, total = await session.run_sync(service.list_users, page=page, per_page=per_page)
    return AdminUserPage(
        items=[AdminUserRead.model_validate(user) for user in users],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.post("/users", response_model=AdminUserRead, status_code=201, summary="Create a user")
async def create_user(
    payload: AdminUserCreate, admin: AdminUser, session: DbSession
) -> AdminUserRead:
    """A new account; the email must be free (409 ``email_taken``)."""
    user = await session.run_sync(service.create_admin_user, payload, actor=admin)
    return AdminUserRead.model_validate(user)


@router.patch("/users/{user_id}", response_model=AdminUserRead, summary="Update a user")
async def update_user(
    user_id: UUID, payload: AdminUserUpdate, admin: AdminUser, session: DbSession
) -> AdminUserRead:
    """Every field is optional; an administrator cannot deactivate their
    own account (422 ``cannot_deactivate_self``) and the last active
    administrator cannot be demoted or deactivated (422 ``last_admin``)."""
    user = await session.run_sync(service.get_user, user_id)
    updated = await session.run_sync(service.update_user, user, payload, actor=admin)
    return AdminUserRead.model_validate(updated)


@router.get("/jobs", response_model=ScheduledJobPage, summary="Scheduled jobs")
async def list_scheduled_jobs(
    session: DbSession,
    admin: AdminUser,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ScheduledJobPage:
    """The recurring jobs picked up by the worker."""
    jobs, total = await session.run_sync(service.list_scheduled_jobs, page=page, per_page=per_page)
    return ScheduledJobPage(
        items=[ScheduledJobRead.model_validate(job) for job in jobs],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.patch("/jobs/{job_id}", response_model=ScheduledJobRead, summary="Update a schedule")
async def update_scheduled_job(
    job_id: UUID, payload: ScheduledJobUpdate, admin: AdminUser, session: DbSession
) -> ScheduledJobRead:
    """Toggles the job and/or changes its crontab; an invalid expression
    answers 422 ``invalid_cron``."""
    job = await session.run_sync(service.get_scheduled_job, job_id)
    updated = await session.run_sync(service.update_scheduled_job, job, payload, actor=admin)
    return ScheduledJobRead.model_validate(updated)


@router.get("/settings", response_model=AppSettingsRead, summary="Application settings")
async def read_settings(session: DbSession, admin: AdminUser) -> AppSettingsRead:
    """The ``app`` namespace: stored values merged over the environment
    defaults, read on every call."""
    return AppSettingsRead.model_validate(await session.run_sync(service.read_app_settings))


@router.patch("/settings", response_model=AppSettingsRead, summary="Update application settings")
async def update_settings(
    payload: AppSettingsUpdate, admin: AdminUser, session: DbSession
) -> AppSettingsRead:
    """Only the provided keys change; returns the effective settings."""
    merged = await session.run_sync(service.update_app_settings, payload, actor=admin)
    return AppSettingsRead.model_validate(merged)


@router.get("/tokens", response_model=list[AdminTokenRead], summary="Every API token")
async def list_all_tokens(session: DbSession, admin: AdminUser) -> list[AdminTokenRead]:
    """Every user's tokens, with their owner's email."""
    tokens = await session.run_sync(service.list_all_tokens)
    return [service.admin_token_payload(token) for token in tokens]


@router.post(
    "/tokens/{token_id}/revoke", response_model=AdminTokenRead, summary="Revoke any API token"
)
async def revoke_any_token(token_id: UUID, admin: AdminUser, session: DbSession) -> AdminTokenRead:
    """Any user's token, including another administrator's (idempotent)."""
    token = await session.run_sync(service.revoke_any_token, token_id, actor=admin)
    return service.admin_token_payload(token)
