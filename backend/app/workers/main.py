"""Verification worker entrypoint (``python -m app.workers.main``).

Two roles in one process:

- **scheduler**: holds the PostgreSQL advisory lock (727272), ticks
  every ``OPENINT_SCHED_TICK_SECONDS`` (default 60 s) and enqueues due
  jobs. If the lock is already held, the process logs that another
  scheduler holds it and keeps running as a claim-only worker.
- **claim loop**: claims jobs with ``FOR UPDATE SKIP LOCKED`` and runs
  them through the registered handlers, completing or failing with
  backoff. Politeness: per-domain minimum interval and a global daily
  fetch budget; when the budget is exhausted, claiming pauses until the
  next UTC day.

SIGTERM/SIGINT set a stop event; the loop exits at the next safe
boundary, releases the advisory lock and closes cleanly.
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
from types import FrameType

from sqlalchemy import Engine

from app.db import get_sync_engine, session_scope
from app.services.jobs import claim_next, complete_job, fail_job
from app.verification.types import DailyBudget, DomainThrottle, verify_settings
from app.workers.executor import JobError, run_job
from app.workers.scheduler import (
    SchedulerReport,
    release_scheduler_lock,
    scheduler_settings,
    scheduler_tick,
    try_acquire_scheduler_lock,
)

logger = logging.getLogger("openint.worker")


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _tick() -> None:
    """One scheduler pass; exceptions are logged, never fatal."""
    try:
        with session_scope() as session:
            report: SchedulerReport = scheduler_tick(session)
    except Exception:
        logger.exception("scheduler tick failed")
        return
    if report.ran or report.enqueued:
        logger.info(
            "scheduler tick ran=%s enqueued=%d notes=%s", report.ran, report.enqueued, report.notes
        )
    for note in report.notes:
        logger.warning("scheduler: %s", note)


def _process_one(worker_id: str, throttle: DomainThrottle, budget: DailyBudget) -> bool:
    """Claim and run at most one job; ``False`` when the queue is idle."""
    if not budget.allow():
        return False
    with session_scope() as session:
        job = claim_next(session, worker_id=worker_id)
        if job is None:
            return False
        logger.info("claimed job %s (%s)", job.id, job.job_type)
        try:
            summary = run_job(session, job, throttle=throttle)
        except JobError as exc:
            fail_job(session, job, f"job error: {exc}")
            logger.warning("job %s failed: %s", job.id, exc)
        except Exception as exc:
            fail_job(session, job, f"unhandled {type(exc).__name__}: {exc}")
            logger.exception("job %s crashed", job.id)
        else:
            complete_job(session, job)
            logger.info("job %s done: %s", job.id, summary)
    budget.consume()
    return True


def main() -> None:
    """Run the worker until SIGTERM/SIGINT."""
    _configure_logging(os.environ.get("OPENINT_LOG_LEVEL", "INFO"))
    verify = verify_settings()
    sched = scheduler_settings()
    worker_id = f"worker-{socket.gethostname()}-{os.getpid()}"

    stop = threading.Event()

    def _handle_signal(signum: int, frame: FrameType | None) -> None:
        stop.set()

    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, _handle_signal)

    engine: Engine = get_sync_engine()
    lock_connection = engine.connect()
    leader = try_acquire_scheduler_lock(lock_connection)
    lock_connection.commit()
    if not leader:
        logger.warning("another scheduler holds the lock; running as claim-only worker")

    throttle = DomainThrottle(verify.domain_interval)
    budget = DailyBudget(verify.daily_budget)
    last_tick = float("-inf")

    logger.info(
        "worker %s started (scheduler=%s, tick=%ss, domain_interval=%ss, daily_budget=%d)",
        worker_id,
        leader,
        sched.tick_seconds,
        verify.domain_interval,
        verify.daily_budget,
    )
    try:
        while not stop.is_set():
            now = time.monotonic()
            if leader and now - last_tick >= sched.tick_seconds:
                last_tick = now
                _tick()

            if not budget.allow():
                logger.warning("daily verification budget exhausted; pausing claims until tomorrow")
                stop.wait(3600.0)
                continue
            if _process_one(worker_id, throttle, budget):
                continue
            stop.wait(1.0)
    finally:
        if leader:
            release_scheduler_lock(lock_connection)
            lock_connection.commit()
        lock_connection.close()
        logger.info("worker %s stopped", worker_id)


if __name__ == "__main__":
    main()
