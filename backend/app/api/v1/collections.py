"""Collection endpoints (``/collections``)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.models import Collection
from app.schemas.collection import (
    CollectionCreate,
    CollectionItemCreate,
    CollectionItemRead,
    CollectionItemUpdate,
    CollectionPage,
    CollectionRead,
    CollectionUpdate,
)
from app.security.deps import require_scope
from app.security.tokens import AuthContext, Scope
from app.services import collections as service

router = APIRouter(
    prefix="/collections",
    tags=["collections"],
    dependencies=[Depends(require_scope(Scope.COLLECTIONS_READ))],
)
CollectionReader = Annotated[AuthContext, Depends(require_scope(Scope.COLLECTIONS_READ))]
CollectionWriter = Annotated[AuthContext, Depends(require_scope(Scope.COLLECTIONS_WRITE))]


async def _load_collection(
    session: DbSession, context: AuthContext, collection_id: UUID
) -> Collection:
    """One collection the caller may see; a private collection of somebody
    else answers 404 (administrators see everything)."""
    return await session.run_sync(service.visible_collection, context.user, collection_id)


@router.get("", response_model=CollectionPage, summary="List collections")
async def list_collections(
    session: DbSession,
    context: CollectionReader,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> CollectionPage:
    """The caller's own collections plus every public one."""
    items, total = await session.run_sync(
        service.list_collections, context.user, page=page, per_page=per_page
    )
    return CollectionPage(
        items=[CollectionRead.model_validate(item) for item in items],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.post("", response_model=CollectionRead, status_code=201, summary="Create a collection")
async def create_collection(
    payload: CollectionCreate, context: CollectionWriter, session: DbSession
) -> CollectionRead:
    """A new private list owned by the caller."""
    collection = await session.run_sync(service.create_collection, payload, actor=context)
    return CollectionRead.model_validate(collection)


@router.get("/{collection_id}", response_model=CollectionRead, summary="One collection")
async def get_collection(
    collection_id: UUID, session: DbSession, context: CollectionReader
) -> CollectionRead:
    return CollectionRead.model_validate(await _load_collection(session, context, collection_id))


@router.patch("/{collection_id}", response_model=CollectionRead, summary="Update a collection")
async def update_collection(
    collection_id: UUID,
    payload: CollectionUpdate,
    context: CollectionWriter,
    session: DbSession,
) -> CollectionRead:
    """Metadata changes and/or the whole item list (``source_ids``)."""
    collection = await _load_collection(session, context, collection_id)
    updated = await session.run_sync(service.update_collection, collection, payload, actor=context)
    return CollectionRead.model_validate(updated)


@router.delete("/{collection_id}", status_code=204, summary="Delete a collection")
async def delete_collection(
    collection_id: UUID, context: CollectionWriter, session: DbSession
) -> None:
    """Removes the list only; the sources stay in the catalog."""
    collection = await _load_collection(session, context, collection_id)
    await session.run_sync(service.delete_collection, collection, actor=context)


@router.post(
    "/{collection_id}/items",
    response_model=CollectionItemRead,
    status_code=201,
    summary="Add a source to a collection",
)
async def add_collection_item(
    collection_id: UUID,
    payload: CollectionItemCreate,
    context: CollectionWriter,
    session: DbSession,
) -> CollectionItemRead:
    """Adds the source, or updates its position and note when it is already
    in the list."""
    collection = await _load_collection(session, context, collection_id)
    item, _created = await session.run_sync(
        service.add_collection_item, collection, payload, actor=context
    )
    return CollectionItemRead.model_validate(item)


@router.patch(
    "/{collection_id}/items/{source_id}",
    response_model=CollectionItemRead,
    summary="Move or annotate a collection item",
)
async def update_collection_item(
    collection_id: UUID,
    source_id: UUID,
    payload: CollectionItemUpdate,
    context: CollectionWriter,
    session: DbSession,
) -> CollectionItemRead:
    collection = await _load_collection(session, context, collection_id)
    item = await session.run_sync(
        service.update_collection_item, collection, source_id, payload, actor=context
    )
    return CollectionItemRead.model_validate(item)


@router.delete("/{collection_id}/items/{source_id}", status_code=204, summary="Remove a source")
async def remove_collection_item(
    collection_id: UUID, source_id: UUID, context: CollectionWriter, session: DbSession
) -> None:
    """Idempotent: removing an absent source succeeds."""
    collection = await _load_collection(session, context, collection_id)
    await session.run_sync(service.remove_collection_item, collection, source_id, actor=context)
