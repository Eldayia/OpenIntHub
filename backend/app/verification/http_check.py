"""HTTP availability checks.

``run_http_check`` fetches a source's homepage through the SSRF-safe
fetcher, classifies the response, and persists one ``SourceVerification``
row plus the resulting source updates:

- 2xx/3xx final (including a conditional 304) -> ``active``;
- 401/403/429, captcha or bot protection -> ``manual_check_required``
  (a source is never marked dead by the automatic checker);
- transport-level failures (timeout, DNS, TLS, refused) ->
  ``temporarily_unavailable``, with a notification flag after three
  consecutive failed checks;
- parked landers and soft 404s -> ``degraded``;
- an SSRF block (e.g. the homepage resolves to a private address) ->
  ``manual_check_required``.

A ``SourceRevision`` snapshot is appended only when the availability
status actually changed. Conditional requests replay the etag and
Last-Modified stored in the previous verification's evidence; a 304
skips body heuristics entirely. Open-source sources also get a HEAD
probe of their repository URL, recorded as a reachable flag in the
evidence. FREE/PAID detection is deliberately not done here.
"""

from __future__ import annotations

import enum
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.models import (
    AvailabilityStatus,
    Checker,
    CheckType,
    Source,
    SourceRevision,
    SourceVerification,
)
from app.verification.heuristics import HeuristicSignals, classify
from app.verification.ssrf import fetch_checked
from app.verification.types import (
    DomainThrottle,
    FetchError,
    FetchResult,
    VerifySettings,
    verify_settings,
)

__all__ = ["run_http_check", "snapshot_source"]

# Computed full-text column: meaningless in a JSON snapshot.
_SNAPSHOT_EXCLUDED = {"search_vector"}
_MANUAL_STATUSES = (401, 403, 429)
_EVIDENCE_SAMPLE_CHARS = 1000


def run_http_check(
    source: Source,
    session: Session,
    *,
    settings: VerifySettings | None = None,
    transport_factory: Callable[[], httpx.BaseTransport] | None = None,
    throttle: DomainThrottle | None = None,
    now: datetime | None = None,
) -> SourceVerification:
    """Check one source, write the verification row and update the source."""
    settings = settings or verify_settings()
    now = now or datetime.now(UTC)
    if throttle is not None:
        throttle.wait(_host_of(source.homepage_url))

    previous = _last_http_verification(session, source.id)
    fetch = fetch_checked(
        source.homepage_url,
        headers=_conditional_headers(previous),
        settings=settings,
        transport_factory=transport_factory,
    )
    signals = classify(fetch)
    status = _availability(fetch, signals)
    repository = _check_repository(source, settings, transport_factory, throttle)

    ok = status is AvailabilityStatus.ACTIVE
    consecutive_failures = 0 if ok else _previous_consecutive_failures(session, source.id) + 1
    evidence: dict[str, Any] = {
        "ok": ok,
        "error": fetch.error.value if fetch.error is not None else None,
        "blocked_reason": fetch.blocked_reason,
        "availability": status.value,
        "signals": {
            "captcha_detected": signals.captcha_detected,
            "parked_domain": signals.parked_domain,
            "login_wall": signals.login_wall,
            "bot_protection": signals.bot_protection,
            "soft_404": signals.soft_404,
        },
        "markers": list(signals.markers),
        "conditional_hit": fetch.status_code == 304,
        "consecutive_failures": consecutive_failures,
        "notify": consecutive_failures >= 3,
        "etag": fetch.headers.get("etag"),
        "last_modified": fetch.headers.get("last_modified"),
        "title": fetch.title,
        "final_url": fetch.final_url,
        "resolved_ips": fetch.resolved_ips,
        "duration_ms": fetch.duration_ms,
        "headers": fetch.headers,
        "redirect_chain": [{"url": hop.url, "status": hop.status} for hop in fetch.redirect_chain],
        "body_sample": fetch.body_sample[:_EVIDENCE_SAMPLE_CHARS],
        "repository": repository,
    }

    verification = SourceVerification(
        source=source,
        check_type=CheckType.HTTP,
        status=status.value,
        http_status=fetch.status_code,
        response_time_ms=fetch.duration_ms,
        final_url=fetch.final_url,
        redirect_chain=[hop.url for hop in fetch.redirect_chain],
        tls_info=fetch.tls_info,
        evidence=evidence,
        error=fetch.error.value if fetch.error is not None else None,
        checker=Checker.WORKER,
        checked_at=now,
    )
    session.add(verification)

    previous_status = source.availability_status
    source.last_http_check_at = now
    source.availability_status = status
    if previous_status != status:
        _append_revision(
            session,
            source,
            reason=f"http check: {previous_status.value} -> {status.value}",
        )
    session.flush()
    return verification


def snapshot_source(source: Source) -> dict[str, Any]:
    """JSON-serializable snapshot of every source column (for revisions)."""
    data: dict[str, Any] = {}
    for column in Source.__table__.columns:
        if column.name in _SNAPSHOT_EXCLUDED:
            continue
        data[column.name] = _jsonable(getattr(source, column.name))
    return data


def _availability(fetch: FetchResult, signals: HeuristicSignals) -> AvailabilityStatus:
    if fetch.error is FetchError.BLOCKED:
        return AvailabilityStatus.MANUAL_CHECK_REQUIRED
    if fetch.error is FetchError.TOO_MANY_REDIRECTS:
        return AvailabilityStatus.TEMPORARILY_UNAVAILABLE
    if signals.parked_domain or signals.soft_404:
        return AvailabilityStatus.DEGRADED
    if signals.captcha_detected or signals.bot_protection:
        return AvailabilityStatus.MANUAL_CHECK_REQUIRED
    status_code = fetch.status_code
    if status_code is None:
        # Transport-level failure: timeout, dns_failure, tls_error, http_error.
        return AvailabilityStatus.TEMPORARILY_UNAVAILABLE
    if 200 <= status_code < 400:
        return AvailabilityStatus.ACTIVE
    if status_code in _MANUAL_STATUSES:
        return AvailabilityStatus.MANUAL_CHECK_REQUIRED
    return AvailabilityStatus.TEMPORARILY_UNAVAILABLE


def _check_repository(
    source: Source,
    settings: VerifySettings,
    transport_factory: Callable[[], httpx.BaseTransport] | None,
    throttle: DomainThrottle | None,
) -> dict[str, Any] | None:
    """HEAD-check the repository URL of open-source sources."""
    if not source.open_source or not source.repository_url:
        return None
    if throttle is not None:
        throttle.wait(_host_of(source.repository_url))
    repository = fetch_checked(
        source.repository_url,
        method="HEAD",
        settings=settings,
        transport_factory=transport_factory,
    )
    return {
        "reachable": repository.ok,
        "status_code": repository.status_code,
        "error": repository.error.value if repository.error is not None else None,
    }


def _conditional_headers(previous: SourceVerification | None) -> dict[str, str]:
    """Replay validators from the previous check's stored evidence."""
    if previous is None:
        return {}
    headers: dict[str, str] = {}
    etag = previous.evidence.get("etag")
    last_modified = previous.evidence.get("last_modified")
    if etag:
        headers["If-None-Match"] = str(etag)
    if last_modified:
        headers["If-Modified-Since"] = str(last_modified)
    return headers


def _last_http_verification(session: Session, source_id: UUID) -> SourceVerification | None:
    return session.scalar(
        select(SourceVerification)
        .where(
            SourceVerification.source_id == source_id,
            SourceVerification.check_type == CheckType.HTTP,
            SourceVerification.checker == Checker.WORKER,
        )
        .order_by(desc(SourceVerification.checked_at))
        .limit(1)
    )


def _previous_consecutive_failures(session: Session, source_id: UUID, *, limit: int = 3) -> int:
    """Count consecutive failed worker checks before this one."""
    rows = session.scalars(
        select(SourceVerification)
        .where(
            SourceVerification.source_id == source_id,
            SourceVerification.check_type == CheckType.HTTP,
            SourceVerification.checker == Checker.WORKER,
        )
        .order_by(desc(SourceVerification.checked_at))
        .limit(limit)
    ).all()
    failures = 0
    for row in rows:
        if row.evidence.get("ok") is False:
            failures += 1
        else:
            break
    return failures


def _append_revision(session: Session, source: Source, *, reason: str) -> None:
    last = session.scalar(
        select(func.max(SourceRevision.revision)).where(SourceRevision.source_id == source.id)
    )
    session.add(
        SourceRevision(
            source=source,
            revision=(last or 0) + 1,
            data=snapshot_source(source),
            changed_by="worker",
            change_reason=reason[:500],
        )
    )


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, enum.Enum):
        return value.value
    return value


def _host_of(url: str) -> str:
    return urlsplit(url).hostname or ""
