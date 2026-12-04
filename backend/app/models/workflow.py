"""Investigation workflows and their ordered steps."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, pg_enum, uuid_pk
from app.models.enums import DifficultyLevel

if TYPE_CHECKING:
    from app.models.note import PersonalNote


class Workflow(Base, TimestampMixin):
    """A reusable investigation method (e.g. "verify a video's origin")."""

    __tablename__ = "workflows"

    id: Mapped[UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    title: Mapped[str] = mapped_column(String(255))
    objective: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    prerequisites: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    difficulty_level: Mapped[DifficultyLevel] = mapped_column(
        pg_enum(DifficultyLevel),
        default=DifficultyLevel.BEGINNER,
        server_default=text("'beginner'"),
    )
    is_published: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    position: Mapped[int] = mapped_column(default=0, server_default=text("0"))

    steps: Mapped[list[WorkflowStep]] = relationship(
        back_populates="workflow",
        lazy="selectin",
        order_by="WorkflowStep.position",
        passive_deletes=True,
        cascade="all, delete-orphan",
    )
    notes: Mapped[list[PersonalNote]] = relationship(back_populates="workflow")


class WorkflowStep(Base):
    """One step of a workflow, ordered by ``position``."""

    __tablename__ = "workflow_steps"

    id: Mapped[UUID] = uuid_pk()
    workflow_id: Mapped[UUID] = mapped_column(ForeignKey("workflows.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    recommended_source_ids: Mapped[list[str]] = mapped_column(
        default=list, server_default=text("'[]'::jsonb")
    )
    tips: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    precautions: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))

    workflow: Mapped[Workflow] = relationship(back_populates="steps")
