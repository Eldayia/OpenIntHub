"""Full-text search over sources, categories and tags.

Sources match when the French text-search vector covers the query (every
word, stemmed) or when the name is close to it (trigram similarity, which
catches typos). They are ranked by ``ts_rank + similarity(name, query)`` so
an exact name match comes first and a description-only match last.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, Float, func, or_, select
from sqlalchemy.orm import Session

from app.models import Category, PricingStatus, Source, Tag

# Below this trigram similarity a name is not considered a typo of the query.
SIMILARITY_THRESHOLD = 0.3
CATEGORY_MATCH_LIMIT = 10
TAG_MATCH_LIMIT = 10


@dataclass(frozen=True)
class Ranked:
    """A row and its relevance (0..1, higher is better)."""

    row: Any
    rank: float


@dataclass(frozen=True)
class SearchResults:
    sources: list[Ranked]
    categories: list[Ranked]
    tags: list[Ranked]


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _name_conditions(name: Any, slug: Any, query: str) -> list[ColumnElement[bool]]:
    pattern = f"%{_escape_like(query)}%"
    return [
        or_(
            name.ilike(pattern, escape="\\"),
            slug.ilike(pattern, escape="\\"),
            func.similarity(name, query) > SIMILARITY_THRESHOLD,
        )
    ]


def _ranked(stmt: Any) -> list[Ranked]:
    return [Ranked(row=row, rank=float(rank)) for row, rank in stmt]


def search(
    session: Session,
    query: str,
    *,
    limit: int = 20,
    include_paid: bool = False,
    section_limit: int = 10,
) -> SearchResults:
    query = query.strip()
    if not query:
        return SearchResults(sources=[], categories=[], tags=[])

    tsquery = func.plainto_tsquery("french", query)
    fts_rank = func.ts_rank(Source.search_vector, tsquery)
    name_similarity = func.similarity(Source.name, query)
    score = (fts_rank + name_similarity).cast(Float).label("rank")
    source_conditions: list[ColumnElement[bool]] = [
        or_(Source.search_vector.op("@@")(tsquery), name_similarity > SIMILARITY_THRESHOLD),
        Source.is_archived.is_(False),
    ]
    if not include_paid:
        source_conditions.append(Source.pricing_status != PricingStatus.PAID_ONLY)
    source_stmt = session.execute(
        select(Source, score)
        .where(*source_conditions)
        .order_by(score.desc(), Source.name.asc())
        .limit(limit)
    )
    sources = _ranked(source_stmt)

    category_score = func.similarity(Category.name, query).cast(Float).label("rank")
    category_stmt = session.execute(
        select(Category, category_score)
        .where(
            *_name_conditions(Category.name, Category.slug, query), Category.is_archived.is_(False)
        )
        .order_by(category_score.desc(), Category.name.asc())
        .limit(section_limit)
    )
    categories = _ranked(category_stmt)

    tag_score = func.similarity(Tag.name, query).cast(Float).label("rank")
    tag_stmt = session.execute(
        select(Tag, tag_score)
        .where(*_name_conditions(Tag.name, Tag.slug, query))
        .order_by(tag_score.desc(), Tag.name.asc())
        .limit(section_limit)
    )
    tags = _ranked(tag_stmt)
    return SearchResults(sources=sources, categories=categories, tags=tags)
