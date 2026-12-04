"""Security-related settings: session cookies, first admin bootstrap, rate
limiting, proxy trust and CORS.

Like ``app.config.Settings`` they are read from ``OPENINT_*`` environment
variables. ``secret_key`` mirrors ``Settings.secret_key`` (``OPENINT_SECRET_KEY``)
so the signing key has a single definition.
"""

from __future__ import annotations

import logging
import secrets
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import get_settings

logger = logging.getLogger("openint.security")

# Only used with ``allow_insecure_dev_secret``: sessions do not survive a
# restart and must never be relied upon outside local development.
_EPHEMERAL_KEY = secrets.token_urlsafe(32)


class SecuritySettings(BaseSettings):
    """Environment-backed security settings (see module docstring)."""

    model_config = SettingsConfigDict(env_prefix="OPENINT_", extra="ignore")

    session_ttl_days: int = Field(default=7, ge=1, le=365)
    secure_cookies: bool = True
    # Allows an empty OPENINT_SECRET_KEY outside production (ephemeral key).
    allow_insecure_dev_secret: bool = False
    # First admin bootstrap, only read when the users table is empty.
    admin_email: str = ""
    admin_password: str = ""
    rate_limit_enabled: bool = True
    rate_limit_rpm: int = Field(default=300, ge=1)
    # Trust X-Forwarded-For / X-Forwarded-Proto (set behind the reverse proxy).
    behind_proxy: bool = False
    # Comma-separated allowed origins; empty means "no CORS middleware".
    # "*" is refused (see ``_refuse_wildcard_origin``).
    cors_origins: str = ""

    @field_validator("cors_origins")
    @classmethod
    def _refuse_wildcard_origin(cls, value: str) -> str:
        """Refuse ``*``: the CORS middleware allows credentials, so a wildcard
        would let any site read cookie-authenticated responses."""
        if "*" in (origin.strip() for origin in value.split(",")):
            raise ValueError(
                "OPENINT_CORS_ORIGINS must not contain '*': requests carry credentials "
                "(cookies), so any site could read authenticated responses. List "
                "explicit origins instead, e.g. https://openint.example.com"
            )
        return value

    @property
    def secret_key(self) -> str:
        """Signing secret for sessions and CSRF tokens (``OPENINT_SECRET_KEY``)."""
        return get_settings().secret_key

    @property
    def session_ttl_seconds(self) -> int:
        return self.session_ttl_days * 24 * 3600

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_security_settings() -> SecuritySettings:
    """Cached settings (call ``cache_clear()`` after changing the environment)."""
    return SecuritySettings()


def get_signing_key() -> str:
    """The secret used to sign sessions and CSRF tokens.

    Raises:
        RuntimeError: when ``OPENINT_SECRET_KEY`` is empty and the insecure
            development fallback is not enabled (never in production).
    """
    settings = get_security_settings()
    if settings.secret_key:
        if len(settings.secret_key) < 32 and get_settings().environment != "test":
            logger.warning(
                "OPENINT_SECRET_KEY is shorter than 32 characters; generate one with "
                "`openssl rand -hex 32`"
            )
        return settings.secret_key
    if settings.allow_insecure_dev_secret and get_settings().environment != "production":
        logger.warning(
            "OPENINT_SECRET_KEY is empty: using an ephemeral signing key "
            "(OPENINT_ALLOW_INSECURE_DEV_SECRET=1, development only)"
        )
        return _EPHEMERAL_KEY
    msg = (
        "OPENINT_SECRET_KEY is not set: refusing to start. Generate one with "
        "`openssl rand -hex 32` (or set OPENINT_ALLOW_INSECURE_DEV_SECRET=1 for "
        "local development only)"
    )
    raise RuntimeError(msg)
