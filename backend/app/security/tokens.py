"""API tokens and authorization scopes.

A plaintext token looks like ``oit_<prefix>_<secret>``: ``prefix`` (8 hex
characters) is stored in clear so the user can recognise the token, the rest
is only stored as a SHA-256 hex digest. Lookups go through ``prefix`` and the
digest is compared in constant time.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.models import ApiToken, User

TOKEN_PREFIX = "oit_"
PREFIX_LENGTH = 8
_SECRET_BYTES = 32


class Scope(StrEnum):
    """What an API token may do. Cookie-authenticated users have every scope."""

    SOURCES_READ = "sources:read"
    SOURCES_WRITE = "sources:write"
    COLLECTIONS_READ = "collections:read"
    COLLECTIONS_WRITE = "collections:write"
    SUBMISSIONS_READ = "submissions:read"
    SUBMISSIONS_WRITE = "submissions:write"
    STATS_READ = "stats:read"
    # Implies every other scope, plus admin-only endpoints for an admin user.
    ADMIN = "admin"


ALL_SCOPES = frozenset(scope.value for scope in Scope)


@dataclass(frozen=True)
class AuthContext:
    """Who is calling the API: a user through the session cookie (all scopes)
    or through a bearer token (the token's scopes only)."""

    user: User
    scopes: frozenset[str] = ALL_SCOPES
    token: ApiToken | None = None
    ip: str | None = None

    @property
    def via_token(self) -> bool:
        return self.token is not None

    @property
    def token_id(self) -> UUID | None:
        return self.token.id if self.token is not None else None

    @property
    def is_admin(self) -> bool:
        return self.user.is_admin

    def has_scope(self, scope: Scope) -> bool:
        """Cookie sessions have every scope; tokens need it (or ``admin``)."""
        if not self.via_token:
            return True
        return scope.value in self.scopes or Scope.ADMIN.value in self.scopes


def hash_api_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def generate_api_token() -> tuple[str, str, str]:
    """Return ``(plaintext, prefix, hash)`` for a new token."""
    prefix = secrets.token_hex(PREFIX_LENGTH // 2)
    secret = secrets.token_urlsafe(_SECRET_BYTES)
    plaintext = f"{TOKEN_PREFIX}{prefix}_{secret}"
    return plaintext, prefix, hash_api_token(plaintext)


def parse_api_token(value: str) -> str | None:
    """Return the token's prefix when ``value`` is a well-formed token."""
    _, separator, rest = value.partition(TOKEN_PREFIX)
    prefix, underscore, secret = rest.partition("_")
    if not separator or not underscore or len(prefix) != PREFIX_LENGTH or not secret:
        return None
    return prefix


def token_matches(token: ApiToken, plaintext: str) -> bool:
    """Constant-time comparison of the stored hash with ``plaintext``."""
    return hmac.compare_digest(token.token_hash, hash_api_token(plaintext))
