"""Favorites: bookmarked sources, one row per (user, source).

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import Favorite, Source, User
from app.security.audit import record_audit
from app.security.tokens import AuthContext

__all__ = ["add_favorite", "list_favorites", "remove_favorite"]


def list_favorites(
    session: Session, user: User, *, page: int = 1, per_page: int = 25
) -> tuple[list[Favorite], int]:
    """The user's favorites, newest first."""
    conditions = [Favorite.user_id == user.id]
    total: int = session.scalar(select(func.count()).select_from(Favorite).where(*conditions)) or 0
    stmt = (
        select(Favorite)
        .where(*conditions)
        .order_by(Favorite.created_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    items: list[Favorite] = list(session.scalars(stmt))
    return items, total


def add_favorite(session: Session, user: User, source_id: UUID, *, actor: AuthContext) -> Favorite:
    """Bookmark a source; adding the same source twice is a no-op."""
    source = session.get(Source, source_id)
    if source is None:
        raise ApiError(404, "Source not found", code="source_not_found")
    favorite = session.get(Favorite, (user.id, source_id))
    if favorite is None:
        favorite = Favorite(user_id=user.id, source_id=source_id)
        session.add(favorite)
        session.flush()
        session.refresh(favorite)
        record_audit(
            session,
            "favorite.add",
            actor=actor,
            entity_type="favorite",
            entity_id=str(source_id),
            details={"source_id": str(source_id)},
        )
    return favorite


def remove_favorite(session: Session, user: User, source_id: UUID, *, actor: AuthContext) -> None:
    """Idempotent: removing an absent favorite succeeds."""
    favorite = session.get(Favorite, (user.id, source_id))
    if favorite is None:
        return
    session.delete(favorite)
    session.flush()
    record_audit(
        session,
        "favorite.remove",
        actor=actor,
        entity_type="favorite",
        entity_id=str(source_id),
        details={"source_id": str(source_id)},
    )
