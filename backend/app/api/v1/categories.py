"""Category endpoints (``/categories``)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbSession
from app.api.errors import ApiError
from app.models import Category
from app.schemas.category import (
    CategoryCreate,
    CategoryRead,
    CategoryTreeCounted,
    CategoryUpdate,
)
from app.security.deps import AdminUser, require_scope
from app.security.tokens import Scope
from app.services import categories as service

router = APIRouter(
    prefix="/categories",
    tags=["categories"],
    dependencies=[Depends(require_scope(Scope.SOURCES_READ))],
)


async def _load_category(session: AsyncSession, category_id: UUID) -> Category:
    category = await session.run_sync(service.get_category, category_id)
    if category is None:
        raise ApiError(404, "Category not found", code="category_not_found")
    return category


@router.get("", response_model=list[CategoryRead], summary="Flat category list")
async def list_categories(session: DbSession, include_archived: bool = False) -> list[CategoryRead]:
    categories = await session.run_sync(service.list_categories, include_archived=include_archived)
    return [CategoryRead.model_validate(category) for category in categories]


@router.get("/tree", response_model=list[CategoryTreeCounted], summary="Category tree")
async def category_tree(
    session: DbSession, include_archived: bool = False
) -> list[CategoryTreeCounted]:
    """Nested tree; ``source_count`` counts live sources filed under the
    category or any of its descendants."""
    return await session.run_sync(service.category_tree, include_archived=include_archived)


@router.post("", response_model=CategoryRead, status_code=201, summary="Create a category")
async def create_category(
    payload: CategoryCreate, context: AdminUser, session: DbSession
) -> CategoryRead:
    category = await session.run_sync(service.create_category, payload, actor=context)
    return CategoryRead.model_validate(category)


@router.patch("/{category_id}", response_model=CategoryRead, summary="Update a category")
async def update_category(
    category_id: UUID, payload: CategoryUpdate, _: AdminUser, session: DbSession
) -> CategoryRead:
    category = await _load_category(session, category_id)
    updated = await session.run_sync(service.update_category, category, payload)
    return CategoryRead.model_validate(updated)


@router.post("/{category_id}/archive", response_model=CategoryRead, summary="Archive a category")
async def archive_category(category_id: UUID, _: AdminUser, session: DbSession) -> CategoryRead:
    """Hidden from default listings; its sources are untouched (unarchive with
    ``PATCH {"is_archived": false}``)."""
    category = await _load_category(session, category_id)
    archived = await session.run_sync(service.archive_category, category)
    return CategoryRead.model_validate(archived)
