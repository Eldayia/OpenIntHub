"""Category tree and tags."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.source import Source


class Category(Base, TimestampMixin):
    """A node of the taxonomy. Slugs are unique across the whole tree so seeds
    and imports can reference a category by its slug alone."""

    __tablename__ = "categories"
    __table_args__ = (Index("ix_categories_parent_id", "parent_id"),)

    id: Mapped[UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    position: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    icon: Mapped[str | None] = mapped_column(String(100))
    is_archived: Mapped[bool] = mapped_column(default=False, server_default=text("false"))

    parent: Mapped[Category | None] = relationship(
        back_populates="children", remote_side="Category.id"
    )
    children: Mapped[list[Category]] = relationship(
        back_populates="parent", order_by="Category.position"
    )
    sources: Mapped[list[Source]] = relationship(
        back_populates="categories", secondary="source_categories", passive_deletes=True
    )


class Tag(CreatedAtMixin, Base):
    """A free-form label attached to sources."""

    __tablename__ = "tags"

    id: Mapped[UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    name: Mapped[str] = mapped_column(String(200))

    sources: Mapped[list[Source]] = relationship(
        back_populates="tags", secondary="source_tags", passive_deletes=True
    )
