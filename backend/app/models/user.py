"""User account, per-user settings and API tokens."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, column, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.audit import AuditLog, Notification
    from app.models.collection import Collection, Favorite
    from app.models.note import PersonalNote
    from app.models.source import Source, SourceSubmission


class User(Base, TimestampMixin):
    """A person who can sign in. The deployment is single-admin but the table
    is not limited to one row (service or bot accounts are allowed)."""

    __tablename__ = "users"
    __table_args__ = (
        # Case-insensitive uniqueness without the citext extension.
        Index("uq_users_email_lower", func.lower(column("email")), unique=True),
    )

    id: Mapped[UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(320))
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    is_admin: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    totp_secret: Mapped[str | None] = mapped_column(String(64))
    totp_enabled: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    last_login_at: Mapped[datetime | None]

    settings: Mapped[UserSettings] = relationship(back_populates="user", uselist=False)
    tokens: Mapped[list[ApiToken]] = relationship(back_populates="user", passive_deletes=True)
    collections: Mapped[list[Collection]] = relationship(back_populates="owner")
    favorites: Mapped[list[Favorite]] = relationship(back_populates="user")
    notes: Mapped[list[PersonalNote]] = relationship(back_populates="user")
    sources: Mapped[list[Source]] = relationship(back_populates="added_by_user")
    reviewed_submissions: Mapped[list[SourceSubmission]] = relationship(back_populates="reviewer")
    audit_logs: Mapped[list[AuditLog]] = relationship(back_populates="user")
    notifications: Mapped[list[Notification]] = relationship(
        back_populates="user", passive_deletes=True
    )


class UserSettings(Base):
    """Per-user preferences (theme, language, arbitrary JSON preferences)."""

    __tablename__ = "user_settings"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    theme: Mapped[str] = mapped_column(
        String(32), default="system", server_default=text("'system'")
    )
    language: Mapped[str] = mapped_column(String(16), default="fr", server_default=text("'fr'"))
    preferences: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )

    user: Mapped[User] = relationship(back_populates="settings")


class ApiToken(CreatedAtMixin, Base):
    """A personal API token. Only its hash is stored; ``prefix`` (the first
    characters of the token) is shown so the user can recognise it."""

    __tablename__ = "api_tokens"
    __table_args__ = (Index("ix_api_tokens_user_id", "user_id"),)

    id: Mapped[UUID] = uuid_pk()
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(128))
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    prefix: Mapped[str] = mapped_column(String(8))
    scopes: Mapped[list[str]] = mapped_column(default=list, server_default=text("'[]'::jsonb"))
    expires_at: Mapped[datetime | None]
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]

    user: Mapped[User] = relationship(back_populates="tokens")
