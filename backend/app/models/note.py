"""Personal notes attached to a source and/or a workflow."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.source import Source
    from app.models.user import User
    from app.models.workflow import Workflow


class PersonalNote(Base, TimestampMixin):
    """A private note written by a user about a source, a workflow or nothing
    in particular (both foreign keys are nullable)."""

    __tablename__ = "personal_notes"
    __table_args__ = (Index("ix_personal_notes_user_id", "user_id"),)

    id: Mapped[UUID] = uuid_pk()
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source_id: Mapped[UUID | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"))
    workflow_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workflows.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(255), default="", server_default=text("''"))
    content: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    is_private: Mapped[bool] = mapped_column(default=True, server_default=text("true"))

    user: Mapped[User] = relationship(back_populates="notes")
    source: Mapped[Source | None] = relationship(back_populates="notes")
    workflow: Mapped[Workflow | None] = relationship(back_populates="notes")
