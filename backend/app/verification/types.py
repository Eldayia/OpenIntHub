"""Shared types for the verification package.

Holds the tunable fetch settings (environment: ``OPENINT_VERIFY_*``), the
``FetchResult`` contract produced by the SSRF-safe fetcher, and the two
politeness helpers (per-domain throttle, daily fetch budget) the worker
loop uses to stay respectful.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from functools import lru_cache
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = [
    "DEFAULT_USER_AGENT",
    "DailyBudget",
    "DomainThrottle",
    "FetchError",
    "FetchResult",
    "RedirectHop",
    "VerifySettings",
    "verify_settings",
]

DEFAULT_USER_AGENT = "OpenINTHub-Verifier/0.1 (+https://github.com/openint-hub; respectful checker)"


class FetchError(StrEnum):
    """Why a fetch did not succeed (operational errors, security blocks)."""

    DNS_FAILURE = "dns_failure"
    BLOCKED = "blocked"
    TLS_ERROR = "tls_error"
    TIMEOUT = "timeout"
    HTTP_ERROR = "http_error"
    TOO_LARGE = "too_large"
    TOO_MANY_REDIRECTS = "too_many_redirects"


@dataclass(frozen=True)
class RedirectHop:
    """One hop of the redirect chain: the URL requested and its status."""

    url: str
    status: int


@dataclass
class FetchResult:
    """Outcome of one ``fetch_checked`` call (see ``ssrf.fetch_checked``)."""

    ok: bool
    error: FetchError | None
    final_url: str | None
    redirect_chain: list[RedirectHop] = field(default_factory=list)
    redirect_blocked: bool = False
    status_code: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    title: str | None = None
    body_sample: str = ""
    tls_info: dict[str, Any] = field(default_factory=dict)
    duration_ms: int = 0
    resolved_ips: list[str] = field(default_factory=list)
    blocked_reason: str | None = None


class VerifySettings(BaseSettings):
    """Fetch tunables, overridable through ``OPENINT_VERIFY_*`` variables.

    - ``ALLOWED_PORTS``: JSON array of allowed destination ports.
    - ``ALLOW_PRIVATE_ADDRESSES``: development/testing escape hatch that
      skips the public-address check; never enable it in production.
    - ``DOMAIN_INTERVAL`` / ``DAILY_BUDGET``: politeness controls used by
      the worker loop.
    """

    model_config = SettingsConfigDict(env_prefix="OPENINT_VERIFY_", extra="ignore")

    allowed_ports: set[int] = {80, 443}
    user_agent: str = DEFAULT_USER_AGENT
    domain_interval: float = 2.0
    daily_budget: int = 2000
    connect_timeout: float = 10.0
    read_timeout: float = 15.0
    max_redirects: int = 5
    max_body_bytes: int = 1024 * 1024
    title_bytes: int = 256 * 1024
    sample_bytes: int = 16 * 1024
    allow_private_addresses: bool = False


@lru_cache
def verify_settings() -> VerifySettings:
    """Cached settings (call ``verify_settings.cache_clear()`` in tests)."""
    return VerifySettings()


class DomainThrottle:
    """Minimum interval between two fetches of the same domain."""

    def __init__(self, interval: float) -> None:
        self._interval = max(0.0, interval)
        self._last: dict[str, float] = {}

    def wait(self, domain: str) -> float:
        """Block until ``interval`` has elapsed since the domain's last fetch."""
        now = time.monotonic()
        last = self._last.get(domain)
        delay = 0.0 if last is None else max(0.0, last + self._interval - now)
        if delay:
            time.sleep(delay)
        self._last[domain] = time.monotonic()
        return delay

    def pending_delay(self, domain: str) -> float:
        """Seconds until the domain may be fetched again (never sleeps)."""
        last = self._last.get(domain)
        if last is None:
            return 0.0
        return max(0.0, last + self._interval - time.monotonic())


class DailyBudget:
    """Global cap on fetches per UTC day (resets at midnight)."""

    def __init__(self, limit: int) -> None:
        self._limit = max(0, limit)
        self._day: date | None = None
        self._count = 0

    def allow(self) -> bool:
        today = datetime.now(UTC).date()
        if self._day != today:
            self._day = today
            self._count = 0
        return self._count < self._limit

    def consume(self) -> bool:
        if not self.allow():
            return False
        self._count += 1
        return True
