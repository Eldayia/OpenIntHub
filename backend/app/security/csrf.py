"""CSRF protection: double-submit cookie.

The ``openint_csrf`` cookie is readable by the SPA, which echoes it in the
``X-CSRF-Token`` header of every mutating request. The value is derived from
the session cookie with an HMAC, so a token planted on a parent domain by an
attacker can never match a victim's session.
"""

from __future__ import annotations

import hashlib
import hmac

from app.security.config import get_signing_key

CSRF_COOKIE = "openint_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def derive_csrf_token(session_token: str) -> str:
    """CSRF token bound to ``session_token``."""
    return hmac.new(
        get_signing_key().encode(), b"openint.csrf:" + session_token.encode(), hashlib.sha256
    ).hexdigest()


def constant_time_equals(expected: str, presented: str | None) -> bool:
    return presented is not None and hmac.compare_digest(expected.encode(), presented.encode())
