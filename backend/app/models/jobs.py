"""Background jobs: imports, scheduled jobs and the worker queue."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, pg_enum, uuid_pk
from app.models.enums import ImportStatus, JobStatus

if TYPE_CHECKING:
    from app.models.user import User


class ImportJob(CreatedAtMixin, Base):
    """A bulk import (file or paste) previewed then applied by the admin."""

    __tablename__ = "import_jobs"

    id: Mapped[UUID] = uuid_pk()
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    format: Mapped[str] = mapped_column(String(32))
    filename: Mapped[str | None] = mapped_column(String(512))
    status: Mapped[ImportStatus] = mapped_column(
        pg_enum(ImportStatus), default=ImportStatus.PENDING, server_default=text("'pending'")
    )
    stats: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    errors: Mapped[list[Any]] = mapped_column(default=list, server_default=text("'[]'::jsonb"))
    finished_at: Mapped[datetime | None]

    user: Mapped[User | None] = relationship()


class ScheduledJob(Base):
    """A recurring task (cron expression) picked up by the worker."""

    __tablename__ = "scheduled_jobs"

    id: Mapped[UUID] = uuid_pk()
    job_type: Mapped[str] = mapped_column(String(64))
    schedule_cron: Mapped[str] = mapped_column(String(120))
    config: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    enabled: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    last_run_at: Mapped[datetime | None]
    next_run_at: Mapped[datetime | None]
    last_status: Mapped[str | None] = mapped_column(String(32))


class JobQueue(CreatedAtMixin, Base):
    """The queue polled by the verification worker. Rows are claimed with
    ``FOR UPDATE SKIP LOCKED`` ordered by ``run_at`` then ``priority``."""

    __tablename__ = "job_queue"
    __table_args__ = (Index("ix_job_queue_status_run_at_priority", "status", "run_at", "priority"),)

    id: Mapped[UUID] = uuid_pk()
    job_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    status: Mapped[JobStatus] = mapped_column(
        pg_enum(JobStatus), default=JobStatus.QUEUED, server_default=text("'queued'")
    )
    priority: Mapped[int] = mapped_column(default=100, server_default=text("100"))
    run_at: Mapped[datetime] = mapped_column(server_default=func.now())
    attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(default=3, server_default=text("3"))
    locked_by: Mapped[str | None] = mapped_column(String(128))
    locked_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None]
