"""Job-queue helpers used by the worker: enqueue, claim, complete, fail.

Claiming uses ``FOR UPDATE SKIP LOCKED`` so several workers can poll the
same table without ever taking the same row. Failures requeue with an
exponential backoff (``2**attempts`` minutes, capped at 24 h) until
``max_attempts`` is exhausted, at which point the job is marked failed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import JobQueue, JobStatus

__all__ = [
    "DEFAULT_MAX_ATTEMPTS",
    "backoff",
    "claim_next",
    "complete_job",
    "enqueue",
    "fail_job",
]

DEFAULT_MAX_ATTEMPTS = 3
MAX_BACKOFF = timedelta(hours=24)

_CLAIM_SQL = text(
    """
    UPDATE job_queue
    SET status = 'running', locked_by = :worker_id, locked_at = now()
    WHERE id = (
        SELECT id FROM job_queue
        WHERE status = 'queued' AND run_at <= now()
        ORDER BY priority, run_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id
    """
)


def enqueue(
    session: Session,
    job_type: str,
    payload: dict[str, Any],
    *,
    run_at: datetime | None = None,
    priority: int = 100,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> JobQueue:
    """Queue a job, skipping the insert if the same one is already pending.

    A job counts as pending while another row with the same type and
    payload is queued or running (keeps scheduler ticks idempotent).
    ``run_at`` defaults to the database clock (``server_default now()``)
    so a claim made right after the enqueue is never blocked by clock
    skew between the worker and PostgreSQL.
    """
    duplicate = session.scalar(
        select(JobQueue).where(
            JobQueue.job_type == job_type,
            JobQueue.payload == cast(Any, payload),
            JobQueue.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
        )
    )
    if duplicate is not None:
        return duplicate
    job = JobQueue(
        job_type=job_type,
        payload=payload,
        run_at=run_at,
        priority=priority,
        max_attempts=max_attempts,
    )
    session.add(job)
    session.flush()
    return job


def claim_next(session: Session, *, worker_id: str) -> JobQueue | None:
    """Atomically claim the next runnable job, or ``None`` if the queue is empty."""
    row = session.execute(_CLAIM_SQL, {"worker_id": worker_id}).scalar_one_or_none()
    if row is None:
        return None
    job_id = cast(UUID, row)
    return session.execute(
        select(JobQueue).where(JobQueue.id == job_id).execution_options(populate_existing=True)
    ).scalar_one()


def complete_job(session: Session, job: JobQueue) -> None:
    """Mark a claimed job as done."""
    job.status = JobStatus.DONE
    job.finished_at = datetime.now(UTC)
    session.flush()


def fail_job(session: Session, job: JobQueue, error: str, *, now: datetime | None = None) -> None:
    """Record a failure; requeue with backoff or give up at ``max_attempts``."""
    now = now or datetime.now(UTC)
    job.attempts += 1
    job.last_error = error[:2000]
    if job.attempts >= job.max_attempts:
        job.status = JobStatus.FAILED
        job.finished_at = now
    else:
        job.status = JobStatus.QUEUED
        job.run_at = now + backoff(job.attempts)
        job.locked_by = None
        job.locked_at = None
    session.flush()


def backoff(attempts: int) -> timedelta:
    """Exponential retry delay: 2**attempts minutes, capped at 24 hours."""
    return min(timedelta(minutes=2**attempts), MAX_BACKOFF)
