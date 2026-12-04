"""Collections: the caller's own plus public ones, items with position and
note.

Deleting a collection removes only the list; the sources are preserved.
A private collection is visible to its owner and to administrators; other
users get a 404 (the list endpoint never leaks its existence).

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import Collection, CollectionItem, Source, User
from app.schemas.collection import (
    CollectionCreate,
    CollectionItemCreate,
    CollectionItemUpdate,
    CollectionUpdate,
)
from app.security.audit import record_audit
from app.security.tokens import AuthContext

__all__ = [
    "add_collection_item",
    "create_collection",
    "delete_collection",
    "list_collections",
    "remove_collection_item",
    "update_collection",
    "update_collection_item",
    "visible_collection",
]


def list_collections(
    session: Session, user: User, *, page: int = 1, per_page: int = 25
) -> tuple[list[Collection], int]:
    """The caller's collections plus every public one, by position."""
    conditions = [
        or_(Collection.owner_id == user.id, Collection.is_private.is_(False)),
    ]
    total: int = (
        session.scalar(select(func.count()).select_from(Collection).where(*conditions)) or 0
    )
    stmt = (
        select(Collection)
        .where(*conditions)
        .order_by(Collection.position, Collection.name)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    items: list[Collection] = list(session.scalars(stmt))
    return items, total


def visible_collection(session: Session, user: User, collection_id: UUID) -> Collection:
    """One collection the user may see: their own, any public one, or any
    one at all when they are an administrator."""
    collection = session.get(Collection, collection_id)
    private_others = (
        collection is not None
        and collection.is_private
        and collection.owner_id != user.id
        and not user.is_admin
    )
    if collection is None or private_others:
        raise ApiError(404, "Collection not found", code="collection_not_found")
    return collection


def create_collection(
    session: Session, data: CollectionCreate, *, actor: AuthContext
) -> Collection:
    if session.scalar(select(Collection.id).where(Collection.slug == data.slug)) is not None:
        raise ApiError(409, "This slug is already taken", code="slug_taken")
    collection = Collection(
        slug=data.slug,
        name=data.name,
        description=data.description,
        is_private=data.is_private,
        position=data.position,
        owner_id=actor.user.id,
    )
    session.add(collection)
    session.flush()
    # ``items`` is eagerly loaded on every read path; load it here too so the
    # response never lazy-loads outside the ``run_sync`` greenlet.
    session.refresh(collection, ["items"])
    record_audit(
        session,
        "collection.create",
        actor=actor,
        entity_type="collection",
        entity_id=str(collection.id),
        details={"slug": collection.slug},
    )
    return collection


def update_collection(
    session: Session, collection: Collection, data: CollectionUpdate, *, actor: AuthContext
) -> Collection:
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    source_ids = changes.pop("source_ids", None)
    if "slug" in changes and changes["slug"] and changes["slug"] != collection.slug:
        taken = session.scalar(select(Collection.id).where(Collection.slug == changes["slug"]))
        if taken is not None:
            raise ApiError(409, "This slug is already taken", code="slug_taken")
    for key, value in changes.items():
        if value is None and not Collection.__table__.columns[key].nullable:
            raise ApiError(422, f"'{key}' cannot be null", code="validation_error")
        setattr(collection, key, value)
    if source_ids is not None:
        _replace_items(session, collection, source_ids)
    if not changes and source_ids is None:
        return collection
    session.flush()
    # ``flush`` expires ``updated_at`` (server-side ``onupdate``); reload it
    # (and the eagerly loaded ``items``) before the response reads them.
    session.refresh(collection)
    record_audit(
        session,
        "collection.update",
        actor=actor,
        entity_type="collection",
        entity_id=str(collection.id),
        details={"fields": sorted(changes), "items_replaced": source_ids is not None},
    )
    return collection


def delete_collection(session: Session, collection: Collection, *, actor: AuthContext) -> None:
    """Row deletion only: the sources stay in the catalog."""
    details = {"slug": collection.slug, "items": len(collection.items)}
    session.delete(collection)
    session.flush()
    record_audit(
        session,
        "collection.delete",
        actor=actor,
        entity_type="collection",
        entity_id=str(details["slug"]),
        details=details,
    )


def _replace_items(session: Session, collection: Collection, source_ids: list[UUID]) -> None:
    """Set the collection's items to ``source_ids``, in order; the note of a
    source that stays is preserved."""
    existing = {item.source_id: item for item in collection.items}
    collection.items.clear()
    for position, source_id in enumerate(dict.fromkeys(source_ids)):
        source = session.get(Source, source_id)
        if source is None:
            raise ApiError(422, f"Unknown source id: {source_id}", code="unknown_source")
        previous = existing.get(source_id)
        collection.items.append(
            CollectionItem(
                source=source,
                position=position,
                note=previous.note if previous is not None else None,
            )
        )
    session.flush()


def add_collection_item(
    session: Session,
    collection: Collection,
    data: CollectionItemCreate,
    *,
    actor: AuthContext,
) -> tuple[CollectionItem, bool]:
    """Add a source (or update its position/note when it is already there);
    returns ``(item, created)``."""
    source = session.get(Source, data.source_id)
    if source is None:
        raise ApiError(404, "Source not found", code="source_not_found")
    item = session.get(CollectionItem, (collection.id, data.source_id))
    created = item is None
    if item is None:
        position = data.position
        if position is None:
            current = session.scalar(
                select(func.max(CollectionItem.position)).where(
                    CollectionItem.collection_id == collection.id
                )
            )
            position = (current if current is not None else -1) + 1
        item = CollectionItem(
            collection_id=collection.id,
            source_id=data.source_id,
            position=position,
            note=data.note,
        )
        session.add(item)
    else:
        if data.position is not None:
            item.position = data.position
        if data.note is not None:
            item.note = data.note
    session.flush()
    session.refresh(item)
    record_audit(
        session,
        "collection.item_add" if created else "collection.item_update",
        actor=actor,
        entity_type="collection",
        entity_id=str(collection.id),
        details={"source_id": str(data.source_id), "position": item.position},
    )
    return item, created


def update_collection_item(
    session: Session,
    collection: Collection,
    source_id: UUID,
    data: CollectionItemUpdate,
    *,
    actor: AuthContext,
) -> CollectionItem:
    """Move an item and/or edit its note."""
    item = session.get(CollectionItem, (collection.id, source_id))
    if item is None:
        raise ApiError(404, "Source not in this collection", code="item_not_found")
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        return item
    if "position" in changes:
        item.position = int(changes["position"])
    if "note" in changes:
        item.note = str(changes["note"]) if changes["note"] is not None else None
    session.flush()
    record_audit(
        session,
        "collection.item_update",
        actor=actor,
        entity_type="collection",
        entity_id=str(collection.id),
        details={"source_id": str(source_id), "fields": sorted(changes)},
    )
    return item


def remove_collection_item(
    session: Session, collection: Collection, source_id: UUID, *, actor: AuthContext
) -> None:
    """Idempotent: removing an absent item succeeds."""
    item = session.get(CollectionItem, (collection.id, source_id))
    if item is None:
        return
    session.delete(item)
    session.flush()
    record_audit(
        session,
        "collection.item_remove",
        actor=actor,
        entity_type="collection",
        entity_id=str(collection.id),
        details={"source_id": str(source_id)},
    )
