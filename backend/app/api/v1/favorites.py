"""Favorite endpoints (``/favorites``)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.schemas.collection import FavoritePage, FavoriteRead
from app.security.deps import require_scope
from app.security.tokens import AuthContext, Scope
from app.services import favorites as service

router = APIRouter(
    prefix="/favorites",
    tags=["favorites"],
    dependencies=[Depends(require_scope(Scope.COLLECTIONS_READ))],
)
FavoriteReader = Annotated[AuthContext, Depends(require_scope(Scope.COLLECTIONS_READ))]
FavoriteWriter = Annotated[AuthContext, Depends(require_scope(Scope.COLLECTIONS_WRITE))]


@router.get("", response_model=FavoritePage, summary="List the caller's favorites")
async def list_favorites(
    session: DbSession,
    context: FavoriteReader,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> FavoritePage:
    """Bookmarked sources, newest first."""
    items, total = await session.run_sync(
        service.list_favorites, context.user, page=page, per_page=per_page
    )
    return FavoritePage(
        items=[FavoriteRead.model_validate(item) for item in items],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.post(
    "/{source_id}",
    response_model=FavoriteRead,
    status_code=201,
    summary="Bookmark a source",
)
async def add_favorite(
    source_id: UUID, context: FavoriteWriter, session: DbSession
) -> FavoriteRead:
    """Adding the same source twice is a no-op (the first row is returned)."""
    favorite = await session.run_sync(service.add_favorite, context.user, source_id, actor=context)
    return FavoriteRead.model_validate(favorite)


@router.delete("/{source_id}", status_code=204, summary="Remove a bookmark")
async def remove_favorite(source_id: UUID, context: FavoriteWriter, session: DbSession) -> None:
    """Idempotent: removing a source that is not bookmarked succeeds."""
    await session.run_sync(service.remove_favorite, context.user, source_id, actor=context)
