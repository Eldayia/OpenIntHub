"""Authentication, account and API token payloads.

Read schemas never expose the password hash, the TOTP secret or a token digest;
the plaintext API token is returned exactly once, on creation.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import InputModel, OrmModel
from app.security.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.security.tokens import Scope

EMAIL_MAX_LENGTH = 320
_TOTP_CODE = r"^[0-9]{6}$"


class UserRead(OrmModel):
    """Public profile of the signed-in user."""

    id: UUID
    email: str
    username: str
    display_name: str
    is_admin: bool
    totp_enabled: bool
    last_login_at: datetime | None
    created_at: datetime


class LoginRequest(InputModel):
    """Payload of ``POST /auth/login``."""

    email: str = Field(min_length=3, max_length=EMAIL_MAX_LENGTH)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    totp_code: str | None = Field(default=None, pattern=_TOTP_CODE)


class AuthResponse(BaseModel):
    """Signed-in user plus the CSRF token to echo in ``X-CSRF-Token``."""

    user: UserRead
    csrf_token: str


class TotpSetupResponse(BaseModel):
    """Secret to show as a QR code; enabled only after ``/auth/totp/confirm``."""

    secret: str
    otpauth_url: str


class TotpCodeRequest(InputModel):
    code: str = Field(pattern=_TOTP_CODE)


class TotpDisableRequest(InputModel):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    code: str = Field(pattern=_TOTP_CODE)


class ChangePasswordRequest(InputModel):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class TokenCreate(InputModel):
    """Payload of ``POST /tokens``."""

    name: str = Field(min_length=1, max_length=128)
    scopes: list[Scope] = Field(min_length=1)
    expires_at: datetime | None = Field(
        default=None, description="ISO 8601; naive values are read as UTC"
    )

    @field_validator("expires_at")
    @classmethod
    def _as_utc(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value

    @field_validator("scopes")
    @classmethod
    def _dedupe(cls, value: list[Scope]) -> list[Scope]:
        return list(dict.fromkeys(value))


class TokenRead(OrmModel):
    """An API token; the secret itself is never available after creation."""

    id: UUID
    name: str
    prefix: str
    scopes: list[str]
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class TokenCreated(TokenRead):
    """Creation response: ``token`` is the plaintext secret, shown once."""

    token: str = Field(description="Plaintext token (oit_...); store it now")
