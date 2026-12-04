"""Curated lists of sources (collections), their items and favorites."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.source import Source
    from app.models.user import User


class Collection(Base, TimestampMixin):
    """An ordered set of sources (e.g. "geolocation toolkit"). Private by
    default: only the owner sees it."""

    __tablename__ = "collections"

    id: Mapped[UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    is_private: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    position: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))

    owner: Mapped[User] = relationship(back_populates="collections")
    items: Mapped[list[CollectionItem]] = relationship(
        back_populates="collection",
        lazy="selectin",
        order_by="CollectionItem.position",
        passive_deletes=True,
        cascade="all, delete-orphan",
    )
    sources: Mapped[list[Source]] = relationship(
        back_populates="collections", secondary="collection_items", viewonly=True
    )


class CollectionItem(Base):
    """A source inside a collection, with a position and an optional note."""

    __tablename__ = "collection_items"
    __table_args__ = (Index("ix_collection_items_source_id", "source_id"),)

    collection_id: Mapped[UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True
    )
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    note: Mapped[str | None] = mapped_column(Text)
    added_at: Mapped[datetime] = mapped_column(server_default=func.now())

    collection: Mapped[Collection] = relationship(back_populates="items")
    source: Mapped[Source] = relationship(lazy="joined")


class Favorite(CreatedAtMixin, Base):
    """A source bookmarked by a user."""

    __tablename__ = "favorites"
    __table_args__ = (Index("ix_favorites_source_id", "source_id"),)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True
    )

    user: Mapped[User] = relationship(back_populates="favorites")
    source: Mapped[Source] = relationship(lazy="joined")
