"""Dashboard statistics: every number comes from a live database query."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import false, func, or_, select, true
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AuditLog,
    AvailabilityStatus,
    Category,
    Favorite,
    PricingModel,
    PricingStatus,
    ScheduledJob,
    Source,
    SourceSubmission,
    SubmissionStatus,
    VerificationStatus,
)
from app.schemas.stats import AuditEntry, StatsResponse, Totals, UpcomingVerification

RECENT_DAYS = 30
RECENT_CHANGES = 20
UNAVAILABLE_STATUSES = (
    AvailabilityStatus.DEGRADED,
    AvailabilityStatus.TEMPORARILY_UNAVAILABLE,
    AvailabilityStatus.MANUAL_CHECK_REQUIRED,
    AvailabilityStatus.RESTRICTED,
)


def _source_counts(session: Session, now: datetime) -> dict[str, Any]:
    """One row of counters over live sources (PostgreSQL ``FILTER`` clause)."""

    def count(condition: Any) -> Any:
        return func.count(1).filter(Source.is_archived.is_(false()), condition)

    row = session.execute(
        select(
            count(true()).label("sources"),
            count(
                or_(
                    Source.pricing_model.in_([PricingModel.FREE, PricingModel.FREE_ACCOUNT]),
                    Source.pricing_status == PricingStatus.FREE_CONFIRMED,
                )
            ).label("free"),
            count(Source.open_source.is_(true())).label("open_source"),
            count(Source.created_at > now - timedelta(days=RECENT_DAYS)).label("recent"),
            count(Source.verification_status == VerificationStatus.VERIFIED).label("verified"),
            count(Source.availability_status.in_(UNAVAILABLE_STATUSES)).label("unavailable"),
            count(Source.pricing_model == PricingModel.UNKNOWN).label("pricing_unknown"),
        )
    ).one()
    return {str(key): value for key, value in row._mapping.items()}


def compute_stats(session: Session, *, now: datetime | None = None) -> StatsResponse:
    now = now or datetime.now(UTC)
    counts = _source_counts(session, now)
    categories: int = (
        session.scalar(
            select(func.count()).select_from(Category).where(Category.is_archived.is_(false()))
        )
        or 0
    )
    pending: int = (
        session.scalar(
            select(func.count())
            .select_from(SourceSubmission)
            .where(SourceSubmission.status == SubmissionStatus.PENDING)
        )
        or 0
    )
    favorites: int = session.scalar(select(func.count()).select_from(Favorite)) or 0

    audit_rows: list[AuditLog] = list(
        session.scalars(
            select(AuditLog)
            .options(selectinload(AuditLog.user))
            .order_by(AuditLog.created_at.desc())
            .limit(RECENT_CHANGES)
        )
    )
    recent_changes = [
        AuditEntry(
            id=entry.id,
            action=entry.action,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            details=entry.details,
            ip=entry.ip,
            user_email=entry.user.email if entry.user is not None else None,
            created_at=entry.created_at,
        )
        for entry in audit_rows
    ]
    jobs: list[ScheduledJob] = list(
        session.scalars(
            select(ScheduledJob)
            .where(ScheduledJob.enabled.is_(true()), ScheduledJob.next_run_at.is_not(None))
            .order_by(ScheduledJob.next_run_at)
        )
    )
    upcoming = [
        UpcomingVerification(
            id=job.id,
            job_type=job.job_type,
            schedule_cron=job.schedule_cron,
            next_run_at=job.next_run_at,
        )
        for job in jobs
        if job.next_run_at is not None
    ]
    totals = Totals(
        sources=int(counts["sources"]),
        categories=categories,
        free=int(counts["free"]),
        open_source=int(counts["open_source"]),
        recent=int(counts["recent"]),
        verified=int(counts["verified"]),
        unavailable=int(counts["unavailable"]),
        pricing_unknown=int(counts["pricing_unknown"]),
        pending_submissions=pending,
    )
    return StatsResponse(
        totals=totals,
        generated_at=now,
        favorites_count=favorites,
        recent_changes=recent_changes,
        upcoming_verifications=upcoming,
    )
