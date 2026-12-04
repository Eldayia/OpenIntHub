"""Collection, favorite and personal note schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import InputModel, OrmModel, SlugStr


class CollectionItemRead(OrmModel):
    collection_id: UUID
    source_id: UUID
    position: int
    note: str | None
    added_at: datetime


class CollectionRead(OrmModel):
    id: UUID
    slug: str
    name: str
    description: str
    is_private: bool
    position: int
    owner_id: UUID
    created_at: datetime
    updated_at: datetime
    items: list[CollectionItemRead]


class CollectionCreate(InputModel):
    slug: SlugStr
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    is_private: bool = True
    position: int = 0


class CollectionUpdate(InputModel):
    slug: SlugStr | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    is_private: bool | None = None
    position: int | None = None
    source_ids: list[UUID] | None = Field(default=None, description="replaces the items, in order")


class FavoriteRead(OrmModel):
    user_id: UUID
    source_id: UUID
    created_at: datetime


class PersonalNoteRead(OrmModel):
    id: UUID
    user_id: UUID
    source_id: UUID | None
    workflow_id: UUID | None
    title: str
    content: str
    is_private: bool
    created_at: datetime
    updated_at: datetime


class PersonalNoteCreate(InputModel):
    source_id: UUID | None = None
    workflow_id: UUID | None = None
    title: str = Field(default="", max_length=255)
    content: str = ""
    is_private: bool = True


class PersonalNoteUpdate(InputModel):
    source_id: UUID | None = None
    workflow_id: UUID | None = None
    title: str | None = Field(default=None, max_length=255)
    content: str | None = None
    is_private: bool | None = None


class CollectionItemCreate(InputModel):
    """Payload of ``POST /collections/{id}/items``."""

    source_id: UUID
    position: int | None = None
    note: str | None = None


class CollectionItemUpdate(InputModel):
    """Payload of ``PATCH /collections/{id}/items/{source_id}``: move the
    item and/or edit its note."""

    position: int | None = None
    note: str | None = None


class CollectionPage(BaseModel):
    """One page of collections (the caller's own plus public ones)."""

    items: list[CollectionRead]
    total: int
    page: int
    per_page: int


class FavoritePage(BaseModel):
    """One page of the caller's favorites."""

    items: list[FavoriteRead]
    total: int
    page: int
    per_page: int
