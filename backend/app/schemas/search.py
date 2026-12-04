"""Search payloads."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from app.schemas.source import SourceSearchItem


class CategoryMatch(BaseModel):
    id: UUID
    slug: str
    name: str
    rank: float


class TagMatch(BaseModel):
    id: UUID
    slug: str
    name: str
    rank: float


class SearchResponse(BaseModel):
    """Ranked sources plus the categories and tags matching the query."""

    query: str
    sources: list[SourceSearchItem]
    categories: list[CategoryMatch]
    tags: list[TagMatch]
