"""Job queue mechanics and the scheduler tick.

The queue tests use the rolled-back ``db`` fixture; the SKIP LOCKED and
advisory-lock tests need real concurrent connections, so they run on
the session ``engine`` with explicitly committed (then deleted) rows.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    AvailabilityStatus,
    Favorite,
    JobQueue,
    JobStatus,
    ScheduledJob,
    Source,
    SourceType,
    User,
)
from app.services.jobs import backoff, claim_next, complete_job, enqueue, fail_job
from app.workers.executor import JobError, handle_verify_http, run_job
from app.workers.scheduler import (
    next_run_at,
    release_scheduler_lock,
    scheduler_tick,
    try_acquire_scheduler_lock,
)

NOW = datetime(2026, 12, 4, 12, tzinfo=UTC)


def _suffix() -> str:
    return uuid4().hex[:12]


def make_source(db: Session, **overrides: Any) -> Source:
    fields: dict[str, Any] = {
        "slug": f"source-{_suffix()}",
        "name": f"Source {_suffix()}",
        "homepage_url": f"https://{_suffix()}.example.com/",
        "source_type": SourceType.WEB_TOOL,
    }
    source = Source(**{**fields, **overrides})
    db.add(source)
    db.flush()
    return source


def make_user(db: Session, **overrides: Any) -> User:
    suffix = _suffix()
    fields: dict[str, Any] = {
        "email": f"user-{suffix}@example.com",
        "username": f"user-{suffix}",
        "display_name": "Queue Test User",
        "password_hash": "argon2$placeholder",
    }
    user = User(**{**fields, **overrides})
    db.add(user)
    db.flush()
    return user


def due(job: ScheduledJob, when: datetime = NOW) -> None:
    job.next_run_at = when - timedelta(minutes=1)


# --- Queue mechanics ---------------------------------------------------------


def test_enqueue_is_idempotent_while_pending(db: Session) -> None:
    payload = {"source_id": str(uuid4())}
    first = enqueue(db, "verify_http", payload)
    same = enqueue(db, "verify_http", payload, priority=10)
    assert same.id == first.id
    assert db.scalar(select(func.count()).select_from(JobQueue)) == 1

    first.status = JobStatus.DONE
    db.flush()
    again = enqueue(db, "verify_http", payload)
    assert again.id != first.id
    assert db.scalar(select(func.count()).select_from(JobQueue)) == 2


def test_future_run_at_is_not_claimable(db: Session) -> None:
    enqueue(db, "snooze", {"n": 1}, run_at=datetime.now(UTC) + timedelta(hours=1))
    assert claim_next(db, worker_id="w1") is None


def test_claim_orders_by_priority_and_locks(db: Session) -> None:
    late = enqueue(db, "verify_http", {"n": 1}, priority=100)
    early = enqueue(db, "verify_http", {"n": 2}, priority=10)
    first = claim_next(db, worker_id="w1")
    second = claim_next(db, worker_id="w2")
    assert first is not None
    assert second is not None
    assert first.id == early.id
    assert second.id == late.id
    assert first.status is JobStatus.RUNNING
    assert first.locked_by == "w1"
    assert first.locked_at is not None


def test_complete_job(db: Session) -> None:
    job = enqueue(db, "once", {"n": 1})
    claimed = claim_next(db, worker_id="w1")
    assert claimed is not None
    complete_job(db, claimed)
    assert claimed.status is JobStatus.DONE
    assert claimed.finished_at is not None
    assert job.status is JobStatus.DONE


def test_fail_job_requeues_with_backoff_then_gives_up(db: Session) -> None:
    job = enqueue(db, "flaky", {"n": 1})
    fail_job(db, job, "boom", now=NOW)
    assert job.status.value == JobStatus.QUEUED.value  # .value: keep mypy from narrowing
    assert job.attempts == 1
    assert job.run_at == NOW + timedelta(minutes=2)
    assert job.locked_by is None
    assert job.last_error == "boom"

    fail_job(db, job, "boom", now=NOW)
    assert job.attempts == 2
    assert job.run_at == NOW + timedelta(minutes=4)

    fail_job(db, job, "boom", now=NOW)
    assert job.attempts == 3
    assert job.status == JobStatus.FAILED
    assert job.finished_at == NOW


def test_backoff_is_exponential_and_capped() -> None:
    assert backoff(1) == timedelta(minutes=2)
    assert backoff(3) == timedelta(minutes=8)
    assert backoff(12) == timedelta(hours=24)
    assert backoff(40) == timedelta(hours=24)


def test_two_claimers_never_take_the_same_row(engine: Engine) -> None:
    """SKIP LOCKED: a second connection claims a different row while the
    first one still holds its row lock."""
    with engine.connect() as setup_connection:
        setup = Session(bind=setup_connection)
        urgent = enqueue(setup, "verify_http", {"source_id": "urgent"}, priority=10)
        relaxed = enqueue(setup, "verify_http", {"source_id": "relaxed"}, priority=20)
        setup.commit()
        ids = [urgent.id, relaxed.id]
    try:
        with engine.connect() as connection_a, engine.connect() as connection_b:
            session_a = Session(bind=connection_a)
            session_b = Session(bind=connection_b)
            job_a = claim_next(session_a, worker_id="worker-a")
            job_b = claim_next(session_b, worker_id="worker-b")
            assert job_a is not None
            assert job_b is not None
            assert job_a.id != job_b.id
            assert {job_a.id, job_b.id} == set(ids)
            session_a.rollback()
            session_b.rollback()
    finally:
        with engine.begin() as cleanup:
            cleanup.execute(delete(JobQueue).where(JobQueue.id.in_(ids)))


# --- Handlers ----------------------------------------------------------------


def test_run_job_reports_unknown_job_type(db: Session) -> None:
    job = JobQueue(job_type="mystery", payload={"n": 1})
    db.add(job)
    db.flush()
    summary = run_job(db, job)
    assert "no handler" in summary
    assert "mystery" in (job.last_error or "")


def test_handle_verify_http_validates_payload(db: Session) -> None:
    with pytest.raises(JobError, match="source_id"):
        handle_verify_http(db, {})
    with pytest.raises(JobError, match="not found"):
        handle_verify_http(db, {"source_id": str(uuid4())})


# --- Scheduler ---------------------------------------------------------------


def test_scheduler_tick_creates_default_schedules(db: Session) -> None:
    report = scheduler_tick(db, now=NOW)
    assert report.ran == []
    assert report.enqueued == 0
    jobs = {job.job_type: job for job in db.scalars(select(ScheduledJob))}
    assert set(jobs) == {"verify_priority", "verify_http_all", "verify_pricing"}
    for job in jobs.values():
        assert job.next_run_at is not None
        assert job.next_run_at > NOW
        assert job.last_run_at is None


def test_scheduler_tick_enqueues_due_priority_sources_only(db: Session) -> None:
    scheduler_tick(db, now=NOW)  # create the default schedules
    user = make_user(db)
    popular = make_source(db, popularity_score=80)  # due: never checked
    stale_favorite = make_source(db, popularity_score=1)
    db.add(Favorite(user=user, source=stale_favorite))  # due: favorited, never checked
    recent = make_source(db, popularity_score=90, last_http_check_at=NOW - timedelta(hours=1))
    db.add(Favorite(user=user, source=recent))  # not due: checked an hour ago
    plain = make_source(db, popularity_score=1)  # not due: neither popular nor favorited
    db.flush()

    job = db.scalar(select(ScheduledJob).where(ScheduledJob.job_type == "verify_priority"))
    assert job is not None
    due(job)

    report = scheduler_tick(db, now=NOW)
    assert report.ran == ["verify_priority"]
    queued = db.scalars(select(JobQueue).where(JobQueue.job_type == "verify_http")).all()
    assert {row.payload["source_id"] for row in queued} == {
        str(popular.id),
        str(stale_favorite.id),
    }
    assert all(row.priority == 50 for row in queued)
    assert str(plain.id) not in {row.payload["source_id"] for row in queued}
    assert job.last_run_at == NOW
    assert job.last_status == "ok"
    assert job.next_run_at is not None
    assert job.next_run_at > NOW


def test_scheduler_tick_enqueues_weekly_all_sources(db: Session) -> None:
    scheduler_tick(db, now=NOW)
    old = make_source(db, last_http_check_at=NOW - timedelta(days=8))
    fresh = make_source(db, last_http_check_at=NOW - timedelta(hours=1))
    job = db.scalar(select(ScheduledJob).where(ScheduledJob.job_type == "verify_http_all"))
    assert job is not None
    due(job)

    report = scheduler_tick(db, now=NOW)
    assert report.ran == ["verify_http_all"]
    queued = db.scalars(select(JobQueue).where(JobQueue.job_type == "verify_http")).all()
    assert {row.payload["source_id"] for row in queued} == {str(old.id)}
    assert fresh.id not in {UUID(row.payload["source_id"]) for row in queued}


def test_scheduler_tick_retries_temporarily_unavailable_after_24h(db: Session) -> None:
    stale = make_source(
        db,
        availability_status=AvailabilityStatus.TEMPORARILY_UNAVAILABLE,
        last_http_check_at=NOW - timedelta(hours=25),
    )
    fresh = make_source(
        db,
        availability_status=AvailabilityStatus.TEMPORARILY_UNAVAILABLE,
        last_http_check_at=NOW - timedelta(hours=1),
    )
    report = scheduler_tick(db, now=NOW)  # default schedules are not due yet
    assert report.ran == []
    queued = db.scalars(select(JobQueue).where(JobQueue.job_type == "verify_http")).all()
    assert {row.payload["source_id"] for row in queued} == {str(stale.id)}
    assert fresh.id not in {UUID(row.payload["source_id"]) for row in queued}


def test_scheduler_tick_pricing_is_scheduled_but_not_implemented(db: Session) -> None:
    scheduler_tick(db, now=NOW)
    job = db.scalar(select(ScheduledJob).where(ScheduledJob.job_type == "verify_pricing"))
    assert job is not None
    due(job)
    report = scheduler_tick(db, now=NOW)
    assert report.ran == ["verify_pricing"]
    assert report.enqueued == 0
    assert any("pricing" in note for note in report.notes)
    assert job.last_status == "ok"


def test_next_run_at_uses_utc_and_rejects_garbage() -> None:
    following = next_run_at("0 4 * * *", NOW)
    assert following == datetime(2026, 12, 5, 4, tzinfo=UTC)
    with pytest.raises(ValueError):
        next_run_at("not a cron", NOW)


# --- Advisory lock -----------------------------------------------------------


def test_advisory_lock_has_a_single_holder(engine: Engine) -> None:
    connection_a = engine.connect()
    connection_b = engine.connect()
    try:
        assert try_acquire_scheduler_lock(connection_a) is True
        assert try_acquire_scheduler_lock(connection_b) is False
        assert release_scheduler_lock(connection_a) is True
        assert try_acquire_scheduler_lock(connection_b) is True
        assert release_scheduler_lock(connection_b) is True
    finally:
        connection_a.close()
        connection_b.close()
