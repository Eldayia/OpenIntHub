"""User accounts: creation, lookup, authentication, first-admin bootstrap,
API tokens and the ``create-admin`` CLI.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.

CLI (run from ``backend/`` after ``alembic upgrade head``)::

    python -m app.services.users create-admin --email ADMIN [--password SECRET]

Without ``--password`` the secret is prompted (it then never appears in the
process list or the shell history).
"""

from __future__ import annotations

import argparse
import getpass
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.config import get_settings
from app.models import ApiToken, User
from app.schemas.auth import TokenCreate
from app.security.config import get_security_settings
from app.security.passwords import (
    burn_password_check,
    hash_password,
    needs_rehash,
    validate_password,
    verify_password,
)
from app.security.tokens import generate_api_token
from app.security.totp import verify_totp
from app.services.seeding import slugify

logger = logging.getLogger("openint.users")

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME_MAX_LENGTH = 64


# --------------------------------------------------------------------------
# Accounts
# --------------------------------------------------------------------------


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_email(email: str) -> str:
    """Basic shape check (``local@domain.tld``); raises ``ValueError``."""
    if len(email) > 320 or not _EMAIL_PATTERN.match(email):
        msg = "invalid email address"
        raise ValueError(msg)
    return email


def get_user_by_email(session: Session, email: str) -> User | None:
    """Case-insensitive lookup."""
    user: User | None = session.scalars(
        select(User).where(func.lower(User.email) == normalize_email(email))
    ).first()
    return user


def unique_username(session: Session, base: str) -> str:
    """``base`` or ``base-2``, ``base-3``... whichever is free."""
    root = slugify(base)[:_USERNAME_MAX_LENGTH] or "user"
    if session.scalar(select(User.id).where(User.username == root)) is None:
        return root
    for index in range(2, 10_000):
        candidate = f"{root[: _USERNAME_MAX_LENGTH - 6]}-{index}"
        if session.scalar(select(User.id).where(User.username == candidate)) is None:
            return candidate
    msg = f"cannot derive a unique username from {base!r}"
    raise ValueError(msg)


def create_user(
    session: Session,
    *,
    email: str,
    password: str,
    display_name: str | None = None,
    is_admin: bool = False,
) -> User:
    """Create an account; raises ``ApiError`` (409) when the email is taken
    and ``ValueError`` when the email or the password is invalid."""
    email = normalize_email(email)
    validate_email(email)
    validate_password(password)
    if get_user_by_email(session, email) is not None:
        raise ApiError(409, "A user with this email already exists", code="email_taken")
    local_part = email.split("@", 1)[0]
    user = User(
        email=email,
        username=unique_username(session, local_part),
        display_name=display_name or local_part,
        password_hash=hash_password(password),
        is_admin=is_admin,
    )
    session.add(user)
    session.flush()
    return user


# --------------------------------------------------------------------------
# Authentication
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class LoginResult:
    """Outcome of ``authenticate_user``. ``totp_required`` means the password
    was accepted but the two-factor code is missing."""

    user: User | None
    totp_required: bool = False

    @property
    def ok(self) -> bool:
        return self.user is not None


def authenticate_user(
    session: Session,
    *,
    email: str,
    password: str,
    totp_code: str | None = None,
    now: datetime | None = None,
) -> LoginResult:
    """Verify credentials without leaking why they failed: an unknown email
    costs the same as a wrong password (dummy Argon2 check) and inactive
    accounts are reported like bad passwords."""
    user = get_user_by_email(session, email)
    if user is None:
        burn_password_check(password)
        return LoginResult(user=None)
    if not verify_password(user.password_hash, password) or not user.is_active:
        return LoginResult(user=None)
    if user.totp_enabled:
        if not totp_code:
            return LoginResult(user=None, totp_required=True)
        if not verify_totp(user.totp_secret or "", totp_code):
            return LoginResult(user=None)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = now or datetime.now(UTC)
    return LoginResult(user=user)


def change_password(
    session: Session, user: User, *, current_password: str, new_password: str
) -> None:
    """Set a new password after checking the current one. Sessions issued
    before the change stop working (see ``sessions.password_version``)."""
    if not verify_password(user.password_hash, current_password):
        raise ApiError(400, "Current password is incorrect", code="invalid_password")
    try:
        validate_password(new_password)
    except ValueError as exc:
        raise ApiError(422, str(exc), code="validation_error") from None
    if verify_password(user.password_hash, new_password):
        raise ApiError(
            422, "The new password must differ from the current one", code="password_unchanged"
        )
    user.password_hash = hash_password(new_password)
    session.flush()


def ensure_first_admin(session: Session) -> User | None:
    """Bootstrap: when no user exists, create an administrator from
    ``OPENINT_ADMIN_EMAIL`` / ``OPENINT_ADMIN_PASSWORD``. Returns the created
    user, or ``None`` when a user already exists or the variables are unset
    (a warning is logged in that case)."""
    existing: int = session.scalar(select(func.count()).select_from(User)) or 0
    if existing:
        return None
    settings = get_security_settings()
    email, password = settings.admin_email.strip(), settings.admin_password
    if not email or not password:
        logger.warning(
            "no user exists and OPENINT_ADMIN_EMAIL / OPENINT_ADMIN_PASSWORD are not set: "
            "create an administrator with `python -m app.services.users create-admin "
            "--email ... --password ...`"
        )
        return None
    try:
        admin = create_user(
            session, email=email, password=password, display_name="Admin", is_admin=True
        )
    except (ValueError, ApiError) as exc:
        logger.error("bootstrap: could not create the first admin: %s", exc)
        return None
    logger.info("bootstrap: created the first admin account (%s)", admin.email)
    return admin


def create_admin_account(session: Session, *, email: str, password: str) -> User:
    """Create an administrator, or promote an existing account (CLI)."""
    user = get_user_by_email(session, email)
    if user is None:
        return create_user(
            session, email=email, password=password, display_name="Admin", is_admin=True
        )
    user.is_admin = True
    session.flush()
    return user


# --------------------------------------------------------------------------
# API tokens
# --------------------------------------------------------------------------


def create_api_token(
    session: Session, data: TokenCreate, *, user: User, now: datetime | None = None
) -> tuple[ApiToken, str]:
    """Store a new token; returns ``(row, plaintext)``. The plaintext is only
    ever returned here, never stored."""
    if data.expires_at is not None and data.expires_at <= (now or datetime.now(UTC)):
        raise ApiError(422, "expires_at must be in the future", code="validation_error")
    plaintext, prefix, token_hash = generate_api_token()
    token = ApiToken(
        user=user,
        name=data.name.strip(),
        prefix=prefix,
        token_hash=token_hash,
        scopes=[scope.value for scope in data.scopes],
        expires_at=data.expires_at,
    )
    session.add(token)
    session.flush()
    return token, plaintext


def list_api_tokens(session: Session, user: User) -> list[ApiToken]:
    tokens: list[ApiToken] = list(
        session.scalars(
            select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at)
        )
    )
    return tokens


def revoke_api_token(
    session: Session, user: User, token_id: UUID, *, now: datetime | None = None
) -> ApiToken:
    """Revoke one of ``user``'s tokens (idempotent); 404 when it is not theirs."""
    token: ApiToken | None = session.get(ApiToken, token_id)
    if token is None or token.user_id != user.id:
        raise ApiError(404, "API token not found", code="token_not_found")
    if token.revoked_at is None:
        token.revoked_at = now or datetime.now(UTC)
        session.flush()
    return token


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns the process exit code."""
    parser = argparse.ArgumentParser(
        prog="python -m app.services.users", description="Manage OpenINT Hub accounts."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    create_admin = commands.add_parser("create-admin", help="Create or promote an administrator")
    create_admin.add_argument("--email", required=True)
    create_admin.add_argument(
        "--password", default=None, help="omitted: prompted (kept out of the shell history)"
    )
    create_admin.add_argument(
        "--database-url", default=None, help="defaults to DATABASE_URL from the environment"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    password = args.password or getpass.getpass("Admin password: ")
    engine = create_engine(args.database_url or get_settings().database_url)
    try:
        with Session(engine) as session:
            user = create_admin_account(session, email=args.email, password=password)
            email = user.email
            session.commit()
    except (ValueError, ApiError) as exc:
        logger.error("%s", getattr(exc, "detail", exc))
        return 1
    except SQLAlchemyError as exc:
        logger.error("database error (did you run `alembic upgrade head`?): %s", exc)
        return 2
    finally:
        engine.dispose()
    logger.info("admin account ready: %s", email)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
