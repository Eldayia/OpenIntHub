"""Workflow and import job schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import DifficultyLevel, ImportStatus
from app.schemas.common import InputModel, OrmModel, SlugStr
from app.schemas.source import SourceListItem


class WorkflowStepRead(OrmModel):
    id: UUID
    workflow_id: UUID
    position: int
    title: str
    description: str
    recommended_source_ids: list[str]
    recommended_sources: list[SourceListItem] = Field(
        default=[], description="sources resolved from recommended_source_ids"
    )
    tips: str
    precautions: str


class WorkflowRead(OrmModel):
    id: UUID
    slug: str
    title: str
    objective: str
    prerequisites: str
    difficulty_level: DifficultyLevel
    is_published: bool
    position: int
    created_at: datetime
    updated_at: datetime
    steps: list[WorkflowStepRead]


class WorkflowStepCreate(InputModel):
    title: str = Field(min_length=1, max_length=255)
    description: str = ""
    recommended_source_ids: list[str] = []
    tips: str = ""
    precautions: str = ""


class WorkflowCreate(InputModel):
    slug: SlugStr
    title: str = Field(min_length=1, max_length=255)
    objective: str = ""
    prerequisites: str = ""
    difficulty_level: DifficultyLevel = DifficultyLevel.BEGINNER
    is_published: bool = True
    position: int = 0
    steps: list[WorkflowStepCreate] = []


class WorkflowUpdate(InputModel):
    slug: SlugStr | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    objective: str | None = None
    prerequisites: str | None = None
    difficulty_level: DifficultyLevel | None = None
    is_published: bool | None = None
    position: int | None = None
    steps: list[WorkflowStepCreate] | None = Field(
        default=None, description="replaces every step, in list order"
    )


class WorkflowPage(BaseModel):
    """One page of workflows."""

    items: list[WorkflowRead]
    total: int
    page: int
    per_page: int


class ImportJobRead(OrmModel):
    id: UUID
    user_id: UUID | None
    format: str
    filename: str | None
    status: ImportStatus
    stats: dict[str, Any]
    errors: list[Any]
    created_at: datetime
    finished_at: datetime | None
