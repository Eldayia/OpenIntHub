"""Job handlers: map ``job_type`` payloads to actual work.

Only ``verify_http`` is implemented this round: it loads the source,
runs the SSRF-safe HTTP check and schedules an explicit 24 h retry when
the source ends up ``temporarily_unavailable``. Unknown job types are
completed with a note instead of being retried forever.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.models import AvailabilityStatus, JobQueue, Source
from app.services.jobs import enqueue
from app.verification.http_check import run_http_check
from app.verification.types import DomainThrottle, VerifySettings, verify_settings

__all__ = ["JobError", "run_job"]

_RETRY_AFTER = timedelta(hours=24)


class JobError(Exception):
    """A job could not be processed; the queue should record a failure."""


def handle_verify_http(
    session: Session,
    payload: dict[str, Any],
    *,
    settings: VerifySettings | None = None,
    transport_factory: Callable[[], httpx.BaseTransport] | None = None,
    throttle: DomainThrottle | None = None,
) -> str:
    """Run the HTTP check for ``payload['source_id']`` and persist the result."""
    settings = settings or verify_settings()
    raw = payload.get("source_id")
    if not raw:
        raise JobError("payload missing source_id")
    try:
        source_id = UUID(str(raw))
    except ValueError as exc:
        raise JobError(f"invalid source_id {raw!r}") from exc
    source = session.get(Source, source_id)
    if source is None:
        raise JobError(f"source {source_id} not found")

    verification = run_http_check(
        source,
        session,
        settings=settings,
        transport_factory=transport_factory,
        throttle=throttle,
    )
    _maybe_schedule_retry(session, source, verification.status)
    return f"source {source.slug}: {verification.status}"


def _maybe_schedule_retry(session: Session, source: Source, verification_status: str) -> None:
    """Re-check a flaky source after 24 h (idempotent: skips if already queued)."""
    if verification_status != AvailabilityStatus.TEMPORARILY_UNAVAILABLE.value:
        return
    enqueue(
        session,
        "verify_http",
        {"source_id": str(source.id)},
        run_at=datetime.now(UTC) + _RETRY_AFTER,
        priority=100,
    )


Handler = Callable[..., str]

_HANDLERS: dict[str, Handler] = {"verify_http": handle_verify_http}


def run_job(
    session: Session,
    job: JobQueue,
    *,
    settings: VerifySettings | None = None,
    transport_factory: Callable[[], httpx.BaseTransport] | None = None,
    throttle: DomainThrottle | None = None,
) -> str:
    """Run one claimed job; returns a one-line summary for the logs."""
    handler = _HANDLERS.get(job.job_type)
    if handler is None:
        job.last_error = f"no handler for job_type {job.job_type!r}"
        return f"skipped: no handler for job_type {job.job_type!r}"
    return handler(
        session,
        job.payload,
        settings=settings,
        transport_factory=transport_factory,
        throttle=throttle,
    )
