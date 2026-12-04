"""Content heuristics: classify a fetch into evidence signals.

The marker lists are intentionally small; each documents its
false-positive trade-off. Markers are matched as case-insensitive
substrings against the page title and the 16 KiB body sample, which is
enough to catch the interstitials that matter for availability.

- captcha: challenge widgets and interstitials. A page merely *embedding*
  a captcha widget (e.g. a login form) also trips this; the resulting
  status is ``manual_check_required``, which is the safe outcome either
  way.
- parked_domain: domain-for-sale / parking landers (Sedo, ParkingCrew,
  HugeDomains, Afternic...).
- login_wall: explicit "log in to continue" copy plus any 401.
- bot_protection: 403/429 from a known WAF/CDN vendor, or challenge copy.
- soft_404: a 200 response that is actually a "page not found" page.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.verification.types import FetchResult

__all__ = ["HeuristicSignals", "classify"]

CAPTCHA_MARKERS: tuple[str, ...] = (
    "challenges.cloudflare.com",
    "cf-challenge",
    "just a moment",
    "verify you are human",
    "g-recaptcha",
    "www.google.com/recaptcha",
    "recaptcha.net",
    "h-captcha",
    "hcaptcha.com",
)

PARKED_MARKERS: tuple[str, ...] = (
    "domain is for sale",
    "buy this domain",
    "this domain is parked",
    "domain parking",
    "parkingcrew",
    "sedoparking",
    "hugedomains",
    "afternic",
)

LOGIN_MARKERS: tuple[str, ...] = (
    "log in to continue",
    "login to continue",
    "sign in to continue",
    "sign in to view",
    "please log in",
    "login required",
    "create an account to view",
)

BOT_SERVER_MARKERS: tuple[str, ...] = (
    "cloudflare",
    "akamai",
    "imperva",
    "sucuri",
    "perimeterx",
    "datadome",
)

BOT_BODY_MARKERS: tuple[str, ...] = (
    "checking your browser",
    "attention required",
    "bot verification",
    "enable javascript and cookies to continue",
)

SOFT_404_BODY_MARKERS: tuple[str, ...] = (
    "page not found",
    "the page you are looking for",
    "error 404",
    "404 not found",
)


@dataclass(frozen=True)
class HeuristicSignals:
    """Boolean content signals extracted from one fetch, with matched markers."""

    captcha_detected: bool = False
    parked_domain: bool = False
    login_wall: bool = False
    bot_protection: bool = False
    soft_404: bool = False
    markers: tuple[str, ...] = ()


def classify(result: FetchResult) -> HeuristicSignals:
    """Classify a fetch result (status, headers, title, body sample)."""
    haystack = f"{result.title or ''}\n{result.body_sample}".lower()
    found: list[str] = []

    captcha = _match(haystack, CAPTCHA_MARKERS, "captcha", found)
    parked = _match(haystack, PARKED_MARKERS, "parked", found)
    login = _match(haystack, LOGIN_MARKERS, "login_wall", found)
    if result.status_code == 401:
        login = True
        found.append("login_wall:status_401")

    server = (result.headers.get("server") or "").lower()
    bot = _match(haystack, BOT_BODY_MARKERS, "bot", found)
    if result.status_code in (403, 429) and any(marker in server for marker in BOT_SERVER_MARKERS):
        bot = True
        found.append(f"bot:server_header:{server or 'unknown'}")

    title = (result.title or "").lower()
    soft = "404" in title or "not found" in title
    if soft:
        found.append("soft_404:title")
    if _match(haystack, SOFT_404_BODY_MARKERS, "soft_404", found):
        soft = True

    return HeuristicSignals(
        captcha_detected=captcha,
        parked_domain=parked,
        login_wall=login,
        bot_protection=bot,
        soft_404=soft,
        markers=tuple(found),
    )


def _match(haystack: str, markers: tuple[str, ...], prefix: str, found: list[str]) -> bool:
    matched = False
    for marker in markers:
        if marker in haystack:
            matched = True
            found.append(f"{prefix}:{marker}")
    return matched
