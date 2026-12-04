"""Authentication, session, two-factor and password endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import DbSession, client_ip
from app.api.errors import ApiError
from app.models import User
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    TotpCodeRequest,
    TotpDisableRequest,
    TotpSetupResponse,
    UserRead,
)
from app.security.audit import record_audit
from app.security.config import get_security_settings
from app.security.deps import CookieUser, CurrentUser
from app.security.passwords import verify_password
from app.security.ratelimit import SlidingWindowLimiter
from app.security.sessions import clear_session_cookies, issue_session, set_session_cookies
from app.security.tokens import ALL_SCOPES, AuthContext
from app.security.totp import generate_totp_secret, totp_provisioning_uri, verify_totp
from app.services.users import authenticate_user, change_password, normalize_email

router = APIRouter(prefix="/auth", tags=["auth"])


# --------------------------------------------------------------------------
# Session
# --------------------------------------------------------------------------


@router.post("/login", response_model=AuthResponse, summary="Sign in (sets session cookies)")
async def login(
    payload: LoginRequest, request: Request, response: Response, session: DbSession
) -> AuthResponse:
    """Cookie session + CSRF token. Five failures per IP and email within
    five minutes lock the pair out (429)."""
    limiter: SlidingWindowLimiter = request.app.state.login_limiter
    email = normalize_email(payload.email)
    ip = client_ip(request)
    key = f"{ip}:{email}"
    if limiter.blocked(key):
        raise ApiError(
            429,
            "Too many failed login attempts, try again later",
            code="too_many_attempts",
            headers={"Retry-After": str(limiter.retry_after(key))},
        )
    result = await session.run_sync(
        authenticate_user,
        email=email,
        password=payload.password,
        totp_code=payload.totp_code,
    )
    if result.user is None:
        limiter.hit(key)
        await session.run_sync(
            record_audit,
            "auth.login_failed",
            ip=ip,
            details={"email": email, "totp_required": result.totp_required},
        )
        # Keep the audit row: the error raised below would roll it back.
        await session.commit()
        if result.totp_required:
            raise ApiError(401, "Two-factor code required", code="totp_required")
        raise ApiError(401, "Invalid email or password", code="invalid_credentials")
    limiter.reset(key)
    context = AuthContext(user=result.user, scopes=ALL_SCOPES, ip=ip)
    await session.run_sync(record_audit, "auth.login", actor=context, details={"email": email})
    issued = issue_session(result.user)
    set_session_cookies(response, issued, secure=get_security_settings().secure_cookies)
    return AuthResponse(user=UserRead.model_validate(result.user), csrf_token=issued.csrf_token)


@router.post("/logout", status_code=204, summary="Sign out (clears session cookies)")
async def logout(response: Response, context: CookieUser, session: DbSession) -> None:
    await session.run_sync(record_audit, "auth.logout", actor=context)
    clear_session_cookies(response, secure=get_security_settings().secure_cookies)


@router.get("/me", response_model=UserRead, summary="Current user")
async def me(context: CurrentUser) -> UserRead:
    return UserRead.model_validate(context.user)


# --------------------------------------------------------------------------
# Two-factor (TOTP)
# --------------------------------------------------------------------------


def _set_totp_secret(session: Session, user: User) -> str:
    """Store a pending secret; two-factor is enabled by ``confirm``."""
    if user.totp_enabled:
        raise ApiError(409, "Two-factor authentication is already enabled", code="totp_enabled")
    secret = generate_totp_secret()
    user.totp_secret = secret
    session.flush()
    return secret


def _confirm_totp(session: Session, user: User, code: str) -> None:
    if user.totp_enabled:
        raise ApiError(409, "Two-factor authentication is already enabled", code="totp_enabled")
    if not user.totp_secret:
        raise ApiError(400, "Call /auth/totp/setup first", code="totp_not_setup")
    if not verify_totp(user.totp_secret, code):
        raise ApiError(400, "Invalid two-factor code", code="invalid_totp")
    user.totp_enabled = True
    session.flush()


def _disable_totp(session: Session, user: User, password: str, code: str) -> None:
    if not user.totp_enabled:
        raise ApiError(400, "Two-factor authentication is not enabled", code="totp_not_enabled")
    if not verify_password(user.password_hash, password):
        raise ApiError(400, "Password is incorrect", code="invalid_password")
    if not verify_totp(user.totp_secret or "", code):
        raise ApiError(400, "Invalid two-factor code", code="invalid_totp")
    user.totp_enabled = False
    user.totp_secret = None
    session.flush()


@router.post("/totp/setup", response_model=TotpSetupResponse, summary="Start enabling TOTP")
async def totp_setup(context: CookieUser, session: DbSession) -> TotpSetupResponse:
    """Returns the secret and an ``otpauth://`` URL for the authenticator app."""
    secret = await session.run_sync(_set_totp_secret, context.user)
    return TotpSetupResponse(
        secret=secret, otpauth_url=totp_provisioning_uri(secret, context.user.email)
    )


@router.post("/totp/confirm", response_model=UserRead, summary="Enable TOTP")
async def totp_confirm(
    payload: TotpCodeRequest, context: CookieUser, response: Response, session: DbSession
) -> UserRead:
    """Enables two-factor once the code from the app matches. Other sessions
    are invalidated, this one gets fresh cookies."""
    await session.run_sync(_confirm_totp, context.user, payload.code)
    await session.run_sync(record_audit, "auth.totp_enable", actor=context)
    set_session_cookies(
        response, issue_session(context.user), secure=get_security_settings().secure_cookies
    )
    return UserRead.model_validate(context.user)


@router.post("/totp/disable", response_model=UserRead, summary="Disable TOTP")
async def totp_disable(
    payload: TotpDisableRequest, context: CookieUser, response: Response, session: DbSession
) -> UserRead:
    await session.run_sync(_disable_totp, context.user, payload.password, payload.code)
    await session.run_sync(record_audit, "auth.totp_disable", actor=context)
    set_session_cookies(
        response, issue_session(context.user), secure=get_security_settings().secure_cookies
    )
    return UserRead.model_validate(context.user)


# --------------------------------------------------------------------------
# Password
# --------------------------------------------------------------------------


@router.post("/change-password", response_model=AuthResponse, summary="Change the password")
async def change_password_endpoint(
    payload: ChangePasswordRequest, context: CookieUser, response: Response, session: DbSession
) -> AuthResponse:
    """Every other session is invalidated; the caller stays signed in."""
    await session.run_sync(
        change_password,
        context.user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    await session.run_sync(record_audit, "auth.change_password", actor=context)
    issued = issue_session(context.user)
    set_session_cookies(response, issued, secure=get_security_settings().secure_cookies)
    return AuthResponse(user=UserRead.model_validate(context.user), csrf_token=issued.csrf_token)
