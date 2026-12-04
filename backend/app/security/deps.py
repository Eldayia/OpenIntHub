"""Authentication dependencies.

``get_auth_context`` resolves the caller from a bearer token or from the
session cookie. Cookie-authenticated mutating requests must also carry the
``X-CSRF-Token`` header (double-submit). ``require_scope`` and
``require_admin`` build per-route authorization on top of it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DbSession, client_ip
from app.api.errors import ApiError
from app.models import ApiToken, User
from app.security.config import get_security_settings
from app.security.csrf import (
    CSRF_COOKIE,
    CSRF_HEADER,
    SAFE_METHODS,
    constant_time_equals,
    derive_csrf_token,
)
from app.security.sessions import (
    SESSION_COOKIE,
    issue_session,
    password_version,
    read_session,
    set_session_cookies,
    should_renew,
)
from app.security.tokens import ALL_SCOPES, AuthContext, Scope, parse_api_token, token_matches

_BEARER = "bearer"
_WWW_AUTHENTICATE = {"WWW-Authenticate": "Bearer"}
# Do not write last_used_at more than once per minute per token.
_LAST_USED_INTERVAL = timedelta(minutes=1)


def _unauthorized(detail: str, code: str, *, bearer: bool = False) -> ApiError:
    return ApiError(401, detail, code=code, headers=_WWW_AUTHENTICATE if bearer else None)


def authenticate_token(session: Session, raw_token: str, now: datetime) -> AuthContext:
    """Resolve a plaintext API token into an ``AuthContext`` (sync part)."""
    parsed = parse_api_token(raw_token)
    token: ApiToken | None = None
    if parsed is not None:
        candidate = session.scalars(select(ApiToken).where(ApiToken.prefix == parsed)).first()
        if candidate is not None and token_matches(candidate, raw_token):
            token = candidate
    if token is None:
        raise _unauthorized("Invalid or unknown API token", "invalid_token", bearer=True)
    if token.revoked_at is not None:
        raise _unauthorized("API token has been revoked", "token_revoked", bearer=True)
    if token.expires_at is not None and token.expires_at <= now:
        raise _unauthorized("API token has expired", "token_expired", bearer=True)
    user: User | None = session.get(User, token.user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Invalid or unknown API token", "invalid_token", bearer=True)
    if token.last_used_at is None or now - token.last_used_at >= _LAST_USED_INTERVAL:
        token.last_used_at = now
    return AuthContext(user=user, scopes=frozenset(token.scopes), token=token)


def load_active_user(session: Session, user_id: UUID) -> User | None:
    user: User | None = session.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


async def get_auth_context(request: Request, response: Response, session: DbSession) -> AuthContext:
    """Bearer token when an ``Authorization`` header is present, else the
    session cookie. Cookie sessions are renewed when half their TTL elapsed."""
    settings = get_security_settings()
    ip = client_ip(request)
    scheme, _, credential = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == _BEARER and credential.strip():
        context = await session.run_sync(authenticate_token, credential.strip(), datetime.now(UTC))
        return replace(context, ip=ip)

    cookie = request.cookies.get(SESSION_COOKIE)
    if not cookie:
        raise _unauthorized("Not authenticated", "not_authenticated")
    data = read_session(cookie, max_age=settings.session_ttl_seconds)
    if data is None:
        raise _unauthorized("Session is invalid or expired", "session_invalid")
    user = await session.run_sync(load_active_user, data.user_id)
    if user is None or password_version(user) != data.password_version:
        raise _unauthorized("Session is invalid or expired", "session_invalid")
    if should_renew(data, settings):
        set_session_cookies(response, issue_session(user, settings), secure=settings.secure_cookies)

    if request.method.upper() not in SAFE_METHODS:
        expected = derive_csrf_token(cookie)
        header_ok = constant_time_equals(expected, request.headers.get(CSRF_HEADER))
        cookie_ok = constant_time_equals(expected, request.cookies.get(CSRF_COOKIE))
        if not (header_ok and cookie_ok):
            raise ApiError(
                403,
                "Missing or invalid CSRF token: send the openint_csrf cookie value in the "
                "X-CSRF-Token header",
                code="csrf_failed",
            )
    return AuthContext(user=user, scopes=ALL_SCOPES, ip=ip)


async def require_cookie_auth(
    context: Annotated[AuthContext, Depends(get_auth_context)],
) -> AuthContext:
    """Account management (password, TOTP, logout) needs a browser session."""
    if context.via_token:
        raise ApiError(
            403, "This endpoint requires session authentication", code="session_required"
        )
    return context


def require_scope(scope: Scope) -> Callable[..., Awaitable[AuthContext]]:
    """Dependency factory rejecting tokens that lack ``scope``."""

    async def dependency(
        context: Annotated[AuthContext, Depends(get_auth_context)],
    ) -> AuthContext:
        if not context.has_scope(scope):
            raise ApiError(
                403, f"Token lacks the required scope '{scope.value}'", code="insufficient_scope"
            )
        return context

    return dependency


async def require_admin(
    context: Annotated[AuthContext, Depends(get_auth_context)],
) -> AuthContext:
    """Administrator user, through a session or a token carrying ``admin``."""
    if not context.is_admin or not context.has_scope(Scope.ADMIN):
        raise ApiError(403, "Administrator privileges required", code="forbidden")
    return context


CurrentUser = Annotated[AuthContext, Depends(get_auth_context)]
CookieUser = Annotated[AuthContext, Depends(require_cookie_auth)]
AdminUser = Annotated[AuthContext, Depends(require_admin)]
