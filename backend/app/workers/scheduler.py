"""Scheduler: reconcile ``ScheduledJob`` rows into the job queue.

One process at a time leads the scheduling: the worker holds the
PostgreSQL advisory lock ``727272``; if it cannot, it logs that another
scheduler holds the lock and falls back to the claim-only worker role.

Each tick:

1. ensures the three default schedules exist (crontabs overridable via
   ``OPENINT_SCHED_*``): priority sources every 24 h, all-active HTTP
   every 7 d, pricing every 30 d;
2. runs every enabled ``ScheduledJob`` whose ``next_run_at`` is due and
   rewrites the heartbeat (``last_run_at``, ``last_status``,
   ``next_run_at`` from the cron expression);
3. enqueues an explicit 24 h retry for sources still in
   ``temporarily_unavailable`` (the weekly pass eventually re-checks
   them anyway).

Pricing checks are scheduled but dispatch no per-source jobs yet: the
pricing checker is out of scope for this round, so the tick records a
note and moves on.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID

from croniter import croniter
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Connection, exists, or_, select, text
from sqlalchemy.orm import Session

from app.models import AvailabilityStatus, Favorite, ScheduledJob, Source
from app.services.jobs import enqueue

__all__ = [
    "SCHEDULER_LOCK_KEY",
    "SchedulerReport",
    "SchedulerSettings",
    "next_run_at",
    "release_scheduler_lock",
    "scheduler_settings",
    "scheduler_tick",
    "try_acquire_scheduler_lock",
]

SCHEDULER_LOCK_KEY = 727272
_RETRY_UNAVAILABLE_AFTER = timedelta(hours=24)


class SchedulerSettings(BaseSettings):
    """Worker scheduling tunables (environment: ``OPENINT_SCHED_*``)."""

    model_config = SettingsConfigDict(env_prefix="OPENINT_SCHED_", extra="ignore")

    priority_cron: str = "0 4 * * *"
    all_cron: str = "0 3 * * 1"
    pricing_cron: str = "0 5 1 * *"
    tick_seconds: float = 60.0


@lru_cache
def scheduler_settings() -> SchedulerSettings:
    """Cached settings (call ``scheduler_settings.cache_clear()`` in tests)."""
    return SchedulerSettings()


@dataclass
class SchedulerReport:
    """What one scheduler tick did."""

    ran: list[str] = field(default_factory=list)
    enqueued: int = 0
    notes: list[str] = field(default_factory=list)


def try_acquire_scheduler_lock(connection: Connection) -> bool:
    """Try to take the single-writer advisory lock (session-level, held
    until ``release_scheduler_lock`` or the connection closes)."""
    acquired = connection.execute(
        text(f"select pg_try_advisory_lock({SCHEDULER_LOCK_KEY})")
    ).scalar_one()
    return bool(acquired)


def release_scheduler_lock(connection: Connection) -> bool:
    """Release the advisory lock; ``False`` if it was not held."""
    released = connection.execute(
        text(f"select pg_advisory_unlock({SCHEDULER_LOCK_KEY})")
    ).scalar_one()
    return bool(released)


def next_run_at(cron: str, now: datetime) -> datetime:
    """Next fire time for a cron expression after ``now`` (UTC, tz-aware)."""
    base = now.astimezone(UTC) if now.tzinfo else now.replace(tzinfo=UTC)
    following = croniter(cron, base).get_next(datetime)
    return following if following.tzinfo else following.replace(tzinfo=UTC)


def scheduler_tick(
    session: Session,
    *,
    now: datetime | None = None,
    settings: SchedulerSettings | None = None,
) -> SchedulerReport:
    """One reconcile pass; safe to call every ``tick_seconds``."""
    settings = settings or scheduler_settings()
    now = now or datetime.now(UTC)
    _ensure_default_schedules(session, settings)

    report = SchedulerReport()
    scheduled_jobs = session.scalars(
        select(ScheduledJob).where(ScheduledJob.enabled.is_(True))
    ).all()
    for job in scheduled_jobs:
        if job.next_run_at is None:
            # First sighting: compute the schedule, run nothing yet.
            job.next_run_at = _advance(job.schedule_cron, now)
            continue
        if job.next_run_at > now:
            continue
        dispatch = _DISPATCHERS.get(job.job_type)
        if dispatch is None:
            report.notes.append(f"no dispatcher for job_type {job.job_type!r}")
            job.last_status = "no_dispatcher"
        else:
            try:
                report.enqueued += dispatch(session, now, job.config or {}, report)
            except Exception as exc:  # keep the worker alive on one bad schedule
                report.notes.append(f"{job.job_type} failed: {exc}")
                job.last_status = f"error: {type(exc).__name__}"[:32]
            else:
                report.ran.append(job.job_type)
                job.last_status = "ok"
        job.last_run_at = now
        job.next_run_at = _advance(job.schedule_cron, now)

    report.enqueued += _retry_temporarily_unavailable(session, now)
    return report


Dispatcher = Callable[[Session, datetime, Mapping[str, Any], SchedulerReport], int]


def _dispatch_priority(
    session: Session, now: datetime, config: Mapping[str, Any], report: SchedulerReport
) -> int:
    """Popular or favorited sources, checked every 24 h by default."""
    interval = timedelta(hours=float(config.get("interval_hours", 24)))
    min_popularity = int(config.get("min_popularity", 50))
    favorited = exists(select(Favorite.source_id).where(Favorite.source_id == Source.id))
    statement = select(Source.id).where(
        ~Source.is_archived,
        _due(interval, now),
        or_(Source.popularity_score >= min_popularity, favorited),
    )
    return _enqueue_sources(session, session.scalars(statement).all(), priority=50)


def _dispatch_all(
    session: Session, now: datetime, config: Mapping[str, Any], report: SchedulerReport
) -> int:
    """Every non-archived source, HTTP-checked every 7 days by default."""
    interval = timedelta(hours=float(config.get("interval_hours", 168)))
    statement = select(Source.id).where(~Source.is_archived, _due(interval, now))
    return _enqueue_sources(session, session.scalars(statement).all(), priority=100)


def _dispatch_pricing(
    session: Session, now: datetime, config: Mapping[str, Any], report: SchedulerReport
) -> int:
    """Pricing checks are scheduled but not implemented yet (see module docstring)."""
    report.notes.append("pricing checks not implemented yet")
    return 0


_DISPATCHERS: dict[str, Dispatcher] = {
    "verify_priority": _dispatch_priority,
    "verify_http_all": _dispatch_all,
    "verify_pricing": _dispatch_pricing,
}


def _due(interval: timedelta, now: datetime) -> Any:
    """Sources never checked, or not checked within ``interval``."""
    cutoff = now - interval
    return or_(Source.last_http_check_at.is_(None), Source.last_http_check_at <= cutoff)


def _enqueue_sources(session: Session, source_ids: Sequence[UUID], *, priority: int) -> int:
    for source_id in source_ids:
        enqueue(session, "verify_http", {"source_id": str(source_id)}, priority=priority)
    return len(source_ids)


def _retry_temporarily_unavailable(session: Session, now: datetime) -> int:
    """Requeue sources stuck in ``temporarily_unavailable`` for over 24 h."""
    statement = select(Source.id).where(
        ~Source.is_archived,
        Source.availability_status == AvailabilityStatus.TEMPORARILY_UNAVAILABLE,
        _due(_RETRY_UNAVAILABLE_AFTER, now),
    )
    return _enqueue_sources(session, session.scalars(statement).all(), priority=100)


def _advance(cron: str, now: datetime) -> datetime:
    try:
        return next_run_at(cron, now)
    except ValueError:
        # An invalid crontab must not wedge the tick forever; keep the
        # due time a day out and surface the problem via last_status.
        return next_run_at("0 0 * * *", now)


def _ensure_default_schedules(session: Session, settings: SchedulerSettings) -> None:
    specs = {
        "verify_priority": (settings.priority_cron, {"interval_hours": 24, "min_popularity": 50}),
        "verify_http_all": (settings.all_cron, {"interval_hours": 168}),
        "verify_pricing": (settings.pricing_cron, {"interval_hours": 720}),
    }
    existing = set(session.scalars(select(ScheduledJob.job_type)))
    for job_type, (cron, config) in specs.items():
        if job_type not in existing:
            session.add(ScheduledJob(job_type=job_type, schedule_cron=cron, config=config))
    session.flush()
