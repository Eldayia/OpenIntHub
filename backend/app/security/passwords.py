"""Password hashing with Argon2id (``argon2-cffi``)."""

from __future__ import annotations

import secrets
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256

# Argon2id with the library defaults (64 MiB of memory, 3 iterations, 4 lanes).
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Return the Argon2id encoded hash of ``password``."""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Return ``True`` when ``password`` matches; a malformed hash is a
    mismatch, never an exception."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """``True`` when the hash does not match the current parameters."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def validate_password(password: str) -> str:
    """Check the password policy; raises ``ValueError`` when it is not met."""
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        msg = (
            f"password must be between {MIN_PASSWORD_LENGTH} and "
            f"{MAX_PASSWORD_LENGTH} characters long"
        )
        raise ValueError(msg)
    return password


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """Hash of a random value, verified when the email is unknown so that the
    response time does not reveal whether an account exists."""
    return hash_password(secrets.token_urlsafe(32))


def burn_password_check(password: str) -> None:
    """Spend the CPU time of a real password check without learning anything."""
    verify_password(_dummy_hash(), password)
