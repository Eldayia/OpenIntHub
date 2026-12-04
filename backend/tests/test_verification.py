"""``run_http_check`` against canned transports: status mapping, content
heuristics, conditional requests, revision history, and the retry job.

Every network interaction goes through a ``StubTransport``; DNS is
monkeypatched. Heuristics are also tested unit-level.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AvailabilityStatus,
    Checker,
    CheckType,
    JobQueue,
    Source,
    SourceRevision,
    SourceType,
    SourceVerification,
)
from app.verification.heuristics import HeuristicSignals, classify
from app.verification.http_check import run_http_check
from app.verification.ssrf import DnsResolutionError
from app.verification.types import DailyBudget, DomainThrottle, FetchResult
from app.workers.executor import handle_verify_http

GLOBAL_IP = "93.184.216.34"
NOW = datetime(2026, 12, 4, 12, tzinfo=UTC)
ResponseSpec = tuple[int, dict[str, str], str]


def patch_resolver(monkeypatch: pytest.MonkeyPatch, default: list[str]) -> None:
    def fake(hostname: str, *, lifetime: float = 5.0) -> list[str]:
        return list(default)

    monkeypatch.setattr("app.verification.ssrf.resolve_hostname", fake)


def make_source(db: Session, **overrides: Any) -> Source:
    suffix = uuid4().hex[:12]
    fields: dict[str, Any] = {
        "slug": f"source-{suffix}",
        "name": f"Source {suffix}",
        "homepage_url": f"https://{suffix}.example.com/",
        "source_type": SourceType.WEB_TOOL,
    }
    source = Source(**{**fields, **overrides})
    db.add(source)
    db.flush()
    return source


class StubTransport(httpx.BaseTransport):
    """Canned transport replaying (status, headers, body) specs in order."""

    def __init__(self, *specs: ResponseSpec | Exception) -> None:
        self.specs: list[ResponseSpec | Exception] = list(specs)
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.specs:
            return httpx.Response(500, text="stub exhausted", request=request)
        spec = self.specs.pop(0)
        if isinstance(spec, Exception):
            raise spec
        status, headers, body = spec
        return httpx.Response(status, headers=headers, text=body, request=request)


def _previous_verification(
    db: Session, source: Source, evidence: dict[str, Any], when: datetime
) -> None:
    db.add(
        SourceVerification(
            source=source,
            check_type=CheckType.HTTP,
            status="active",
            checker=Checker.WORKER,
            checked_at=when,
            evidence=evidence,
        )
    )
    db.flush()


PAGE_OK: ResponseSpec = (
    200,
    {"content-type": "text/html; charset=utf-8", "etag": '"v1"', "server": "nginx"},
    "<html><head><title>Example</title></head><body>hello</body></html>",
)


def test_http_200_sets_active_and_records_evidence(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    transport = StubTransport(PAGE_OK)
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)

    assert source.availability_status is AvailabilityStatus.ACTIVE
    assert source.last_http_check_at == NOW
    assert verification.check_type is CheckType.HTTP
    assert verification.checker is Checker.WORKER
    assert verification.status == "active"
    assert verification.http_status == 200
    assert verification.final_url == source.homepage_url
    assert verification.redirect_chain == [source.homepage_url]
    assert verification.evidence["ok"] is True
    assert verification.evidence["etag"] == '"v1"'
    assert verification.evidence["title"] == "Example"
    assert verification.evidence["resolved_ips"] == [GLOBAL_IP]
    assert verification.evidence["consecutive_failures"] == 0

    # unknown -> active is a status change: exactly one revision snapshot.
    revisions = db.scalars(select(SourceRevision).order_by(SourceRevision.revision)).all()
    assert [revision.revision for revision in revisions] == [1]
    assert revisions[0].changed_by == "worker"
    assert "active" in (revisions[0].change_reason or "")
    assert revisions[0].data["name"] == source.name
    assert revisions[0].data["availability_status"] == "active"


def test_http_403_from_cloudflare_requires_manual_check(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    transport = StubTransport(
        (
            403,
            {"server": "cloudflare", "content-type": "text/html"},
            "<html><body>Access denied</body></html>",
        )
    )
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    assert source.availability_status is AvailabilityStatus.MANUAL_CHECK_REQUIRED
    assert verification.status == "manual_check_required"
    assert verification.evidence["signals"]["bot_protection"] is True
    assert "bot:server_header:cloudflare" in verification.evidence["markers"]
    assert verification.evidence["consecutive_failures"] == 1
    assert verification.evidence["notify"] is False


def test_http_429_requires_manual_check(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    transport = StubTransport((429, {}, ""))
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    assert source.availability_status is AvailabilityStatus.MANUAL_CHECK_REQUIRED
    assert verification.evidence["ok"] is False


def test_timeout_is_temporarily_unavailable(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    transport = StubTransport(httpx.ConnectTimeout("connect timed out"))
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    assert source.availability_status is AvailabilityStatus.TEMPORARILY_UNAVAILABLE
    assert verification.evidence["error"] == "timeout"
    assert verification.http_status is None
    assert len(transport.requests) == 1  # an attempt was made


def test_dns_failure_is_temporarily_unavailable(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_such_host(hostname: str, *, lifetime: float = 5.0) -> list[str]:
        raise DnsResolutionError(f"nxdomain: {hostname}")

    monkeypatch.setattr("app.verification.ssrf.resolve_hostname", no_such_host)
    source = make_source(db)
    transport = StubTransport()
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    assert source.availability_status is AvailabilityStatus.TEMPORARILY_UNAVAILABLE
    assert verification.evidence["error"] == "dns_failure"
    assert transport.requests == []


def test_three_consecutive_failures_raise_the_notification_flag(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    _previous_verification(db, source, {"ok": False}, NOW - timedelta(hours=3))
    _previous_verification(db, source, {"ok": False}, NOW - timedelta(hours=2))
    transport = StubTransport(httpx.ConnectTimeout("still down"))
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    assert source.availability_status is AvailabilityStatus.TEMPORARILY_UNAVAILABLE
    assert verification.evidence["consecutive_failures"] == 3
    assert verification.evidence["notify"] is True


def test_parked_page_is_degraded(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    transport = StubTransport(
        (
            200,
            {"content-type": "text/html"},
            "<html><head><title>example.com</title></head><body>This domain is parked."
            " ParkingCrew.</body></html>",
        )
    )
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    assert source.availability_status is AvailabilityStatus.DEGRADED
    assert verification.evidence["signals"]["parked_domain"] is True
    assert verification.evidence["markers"]
    assert verification.evidence["ok"] is False


def test_conditional_headers_replayed_and_304_is_active(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    _previous_verification(
        db,
        source,
        {"etag": '"v1"', "last_modified": "Wed, 21 Oct 2015 07:28:00 GMT", "ok": True},
        NOW - timedelta(hours=2),
    )
    transport = StubTransport((304, {"etag": '"v1"'}, ""))
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    [request] = transport.requests
    assert request.headers["if-none-match"] == '"v1"'
    assert request.headers["if-modified-since"] == "Wed, 21 Oct 2015 07:28:00 GMT"
    assert source.availability_status is AvailabilityStatus.ACTIVE
    assert verification.evidence["conditional_hit"] is True
    assert verification.evidence["ok"] is True
    assert verification.evidence["title"] is None  # body heuristics skipped


def test_no_new_revision_when_status_is_unchanged(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    transport = StubTransport(PAGE_OK, PAGE_OK)
    run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    run_http_check(source, db, transport_factory=lambda: transport, now=NOW + timedelta(minutes=1))
    assert source.availability_status is AvailabilityStatus.ACTIVE
    assert db.scalar(select(func.count()).select_from(SourceRevision)) == 1


def test_open_source_repository_is_head_checked(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db, open_source=True, repository_url="https://repo.example.com/project")
    transport = StubTransport(PAGE_OK, (200, {}, ""))
    verification = run_http_check(source, db, transport_factory=lambda: transport, now=NOW)
    assert len(transport.requests) == 2
    assert transport.requests[1].method == "HEAD"
    assert verification.evidence["repository"] == {
        "reachable": True,
        "status_code": 200,
        "error": None,
    }

    closed = make_source(db, repository_url="https://closed.example.com/repo")
    transport = StubTransport(PAGE_OK)
    verification = run_http_check(closed, db, transport_factory=lambda: transport, now=NOW)
    assert len(transport.requests) == 1
    assert verification.evidence["repository"] is None


def test_failing_check_schedules_one_retry_job(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_resolver(monkeypatch, [GLOBAL_IP])
    source = make_source(db)
    transport = StubTransport(httpx.ConnectTimeout("down"))
    summary = handle_verify_http(
        db, {"source_id": str(source.id)}, transport_factory=lambda: transport
    )
    assert "temporarily_unavailable" in summary
    handle_verify_http(
        db, {"source_id": str(source.id)}, transport_factory=lambda: StubTransport(PAGE_OK)
    )
    queued = db.scalars(select(JobQueue).where(JobQueue.job_type == "verify_http")).all()
    assert len(queued) == 1
    assert queued[0].payload == {"source_id": str(source.id)}
    assert queued[0].run_at is not None
    assert queued[0].run_at > datetime.now(UTC) + timedelta(hours=23)


# --- Heuristics, unit level -------------------------------------------------


def _fetch(**overrides: Any) -> FetchResult:
    defaults: dict[str, Any] = {
        "ok": True,
        "error": None,
        "final_url": "https://x.example.com/",
        "status_code": 200,
    }
    defaults.update(overrides)
    return FetchResult(**defaults)


def test_heuristics_clean_page_has_no_signals() -> None:
    signals = classify(_fetch(title="Docs", body_sample="A perfectly normal page."))
    assert signals == HeuristicSignals()


def test_heuristics_captcha() -> None:
    signals = classify(_fetch(body_sample="<script src='https://www.google.com/recaptcha/api.js'>"))
    assert signals.captcha_detected is True
    assert "captcha:www.google.com/recaptcha" in signals.markers


def test_heuristics_parked() -> None:
    signals = classify(_fetch(body_sample="This domain is for sale. Buy this domain!"))
    assert signals.parked_domain is True
    assert any(marker.startswith("parked:") for marker in signals.markers)


def test_heuristics_login_wall_body_and_401() -> None:
    signals = classify(_fetch(body_sample="Please log in to continue reading."))
    assert signals.login_wall is True
    assert classify(_fetch(status_code=401, body_sample="")).login_wall is True


def test_heuristics_bot_protection() -> None:
    blocked = classify(_fetch(status_code=403, headers={"server": "cloudflare"}))
    assert blocked.bot_protection is True
    challenge = classify(_fetch(body_sample="Checking your browser before accessing."))
    assert challenge.bot_protection is True


def test_heuristics_soft_404() -> None:
    by_title = classify(_fetch(title="Page Not Found"))
    assert by_title.soft_404 is True
    by_body = classify(_fetch(body_sample="Sorry, the page you are looking for does not exist."))
    assert by_body.soft_404 is True


# --- Politeness helpers ------------------------------------------------------


def test_domain_throttle_enforces_interval() -> None:
    throttle = DomainThrottle(60.0)
    assert throttle.wait("example.com") == 0.0
    assert throttle.pending_delay("example.com") > 50.0
    assert throttle.pending_delay("other.example.org") == 0.0


def test_daily_budget_caps_and_resets() -> None:
    budget = DailyBudget(2)
    assert budget.consume() is True
    assert budget.consume() is True
    assert budget.allow() is False
    assert budget.consume() is False
