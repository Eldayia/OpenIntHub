"""Signed session cookie (``itsdangerous``).

``openint_session`` holds ``{uid, pv, iat}``: the user id, a fingerprint of
the credentials (so a password or two-factor change invalidates every session
issued before it) and the issue time. The cookie is signed, not encrypted:
nothing confidential travels in it. Its lifetime is ``session_ttl_days``
(absolute for one cookie) and it is re-issued once half of it elapsed, so an
active user never gets logged out while an idle one is after the full TTL.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID

from fastapi import Response
from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.models import User
from app.security.config import SecuritySettings, get_security_settings, get_signing_key
from app.security.csrf import CSRF_COOKIE, derive_csrf_token

SESSION_COOKIE = "openint_session"
COOKIE_PATH = "/"
_SALT = "openint.session"


@dataclass(frozen=True)
class SessionData:
    user_id: UUID
    issued_at: datetime
    password_version: str


@dataclass(frozen=True)
class IssuedSession:
    token: str
    csrf_token: str
    max_age: int


def password_version(user: User) -> str:
    """Fingerprint of the credentials (password hash, TOTP state): sessions
    issued before a password or two-factor change are rejected."""
    material = f"{user.password_hash}|{int(user.totp_enabled)}"
    return hashlib.sha256(material.encode()).hexdigest()[:16]


@lru_cache(maxsize=8)
def _serializer(key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(key, salt=_SALT, signer_kwargs={"digest_method": hashlib.sha256})


def issue_session(
    user: User, settings: SecuritySettings | None = None, *, now: datetime | None = None
) -> IssuedSession:
    """Sign a new session for ``user`` together with its CSRF token."""
    settings = settings or get_security_settings()
    now = now or datetime.now(UTC)
    payload: dict[str, Any] = {
        "uid": str(user.id),
        "pv": password_version(user),
        "iat": int(now.timestamp()),
    }
    token = _serializer(get_signing_key()).dumps(payload)
    return IssuedSession(
        token=token, csrf_token=derive_csrf_token(token), max_age=settings.session_ttl_seconds
    )


def read_session(token: str, *, max_age: int) -> SessionData | None:
    """Decode and verify a session cookie; ``None`` when invalid or expired
    (the signature timestamp and the payload issue time must both be recent)."""
    try:
        payload: dict[str, Any] = _serializer(get_signing_key()).loads(token, max_age=max_age)
        data = SessionData(
            user_id=UUID(str(payload["uid"])),
            issued_at=datetime.fromtimestamp(int(payload["iat"]), UTC),
            password_version=str(payload["pv"]),
        )
    except (BadSignature, KeyError, TypeError, ValueError):
        return None
    if datetime.now(UTC) - data.issued_at > timedelta(seconds=max_age):
        return None
    return data


def should_renew(data: SessionData, settings: SecuritySettings) -> bool:
    """Sliding renewal: re-issue once half the TTL has elapsed."""
    age = datetime.now(UTC) - data.issued_at
    return age >= timedelta(seconds=settings.session_ttl_seconds // 2)


def set_session_cookies(response: Response, issued: IssuedSession, *, secure: bool) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        issued.token,
        max_age=issued.max_age,
        path=COOKIE_PATH,
        httponly=True,
        secure=secure,
        samesite="lax",
    )
    response.set_cookie(
        CSRF_COOKIE,
        issued.csrf_token,
        max_age=issued.max_age,
        path=COOKIE_PATH,
        httponly=False,
        secure=secure,
        samesite="lax",
    )


def clear_session_cookies(response: Response, *, secure: bool) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path=COOKIE_PATH, secure=secure, httponly=True, samesite="lax"
    )
    response.delete_cookie(
        CSRF_COOKIE, path=COOKIE_PATH, secure=secure, httponly=False, samesite="lax"
    )
