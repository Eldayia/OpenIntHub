"""Verification package: SSRF-safe fetching, content heuristics, HTTP checks."""

from app.verification.heuristics import HeuristicSignals, classify
from app.verification.http_check import run_http_check, snapshot_source
from app.verification.ssrf import (
    DnsResolutionError,
    SafeHttpClient,
    SsrfBlockedError,
    ValidatedTarget,
    fetch_checked,
    validate_url,
)
from app.verification.types import (
    FetchError,
    FetchResult,
    RedirectHop,
    VerifySettings,
    verify_settings,
)

__all__ = [
    "DnsResolutionError",
    "FetchError",
    "FetchResult",
    "HeuristicSignals",
    "RedirectHop",
    "SafeHttpClient",
    "SsrfBlockedError",
    "ValidatedTarget",
    "VerifySettings",
    "classify",
    "fetch_checked",
    "run_http_check",
    "snapshot_source",
    "validate_url",
    "verify_settings",
]
