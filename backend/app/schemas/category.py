"""Category and tag schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.schemas.common import InputModel, OrmModel, SlugStr


class CategoryRead(OrmModel):
    """Flat category (see ``CategoryTree`` for the nested form)."""

    id: UUID
    slug: str
    name: str
    name_en: str | None
    description: str | None
    parent_id: UUID | None
    position: int
    icon: str | None
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class CategoryTree(CategoryRead):
    """Category with its children, recursively."""

    children: list[CategoryTree] = []


class CategoryTreeCounted(CategoryRead):
    """``GET /categories/tree`` node: children plus the number of live sources
    filed under the category or any of its descendants."""

    source_count: int
    children: list[CategoryTreeCounted] = []


class CategoryCreate(InputModel):
    slug: SlugStr
    name: str = Field(min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    description: str | None = None
    parent_id: UUID | None = None
    position: int = 0
    icon: str | None = Field(default=None, max_length=100)


class CategoryUpdate(InputModel):
    """All fields optional: only provided ones are changed."""

    slug: SlugStr | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    description: str | None = None
    parent_id: UUID | None = None
    position: int | None = None
    icon: str | None = Field(default=None, max_length=100)
    is_archived: bool | None = None


class TagRead(OrmModel):
    id: UUID
    slug: str
    name: str
    created_at: datetime


class TagWithCount(TagRead):
    """Tag with its number of live sources."""

    source_count: int


class TagCreate(InputModel):
    """Payload of ``POST /tags``; ``slug`` is derived from the name by default."""

    name: str = Field(min_length=1, max_length=200)
    slug: SlugStr | None = None
