"""Search endpoint (``/search``)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.schemas.search import CategoryMatch, SearchResponse, TagMatch
from app.schemas.source import SourceListItem, SourceSearchItem
from app.security.deps import require_scope
from app.security.tokens import Scope
from app.services.search import Ranked
from app.services.search import search as search_service

router = APIRouter(tags=["search"], dependencies=[Depends(require_scope(Scope.SOURCES_READ))])


def _match[model: CategoryMatch | TagMatch](model: type[model], item: Ranked) -> model:
    row = item.row
    return model(id=row.id, slug=row.slug, name=row.name, rank=item.rank)


@router.get("/search", response_model=SearchResponse, summary="Search sources, categories, tags")
async def search(
    session: DbSession,
    q: Annotated[str, Query(min_length=2, max_length=200, description="Free text, French")],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    include_paid: bool = False,
) -> SearchResponse:
    """French full-text search on name and description, with a trigram
    fallback on the name for typos; most relevant first."""
    results = await session.run_sync(search_service, q, limit=limit, include_paid=include_paid)
    sources = [
        SourceSearchItem(**SourceListItem.model_validate(item.row).model_dump(), rank=item.rank)
        for item in results.sources
    ]
    categories = [_match(CategoryMatch, item) for item in results.categories]
    tags = [_match(TagMatch, item) for item in results.tags]
    return SearchResponse(query=q.strip(), sources=sources, categories=categories, tags=tags)
