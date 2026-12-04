"""Category tree operations: ordered lists, per-category source counts
(descendants included), create / update / archive.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any
from uuid import UUID

from sqlalchemy import false, select
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import Category, Source, source_categories
from app.schemas.category import CategoryCreate, CategoryRead, CategoryTreeCounted, CategoryUpdate
from app.security.audit import record_audit
from app.security.tokens import AuthContext


def load_children(
    session: Session, *, include_archived: bool = False
) -> dict[UUID | None, list[Category]]:
    """Categories grouped by parent id (``None`` for roots), each list ordered
    by ``position`` then ``name``. A live category whose parent is hidden by
    the filter is attached to the roots so it never disappears."""
    stmt = select(Category)
    if not include_archived:
        stmt = stmt.where(Category.is_archived.is_(false()))
    categories: list[Category] = list(
        session.scalars(stmt.order_by(Category.position, Category.name))
    )
    visible = {category.id for category in categories}
    children: dict[UUID | None, list[Category]] = defaultdict(list)
    for category in categories:
        parent_id = category.parent_id if category.parent_id in visible else None
        children[parent_id].append(category)
    return children


def descendant_ids(session: Session, slug: str) -> set[UUID]:
    """Ids of the category with ``slug`` and of all its descendants."""
    rows = session.execute(select(Category.id, Category.parent_id, Category.slug)).all()
    target = next((category_id for category_id, _, row_slug in rows if row_slug == slug), None)
    if target is None:
        return set()
    children: dict[UUID | None, list[UUID]] = defaultdict(list)
    for category_id, parent_id, _ in rows:
        children[parent_id].append(category_id)
    ids: set[UUID] = set()
    stack = [target]
    while stack:
        current = stack.pop()
        ids.add(current)
        stack.extend(children[current])
    return ids


def list_categories(session: Session, *, include_archived: bool = False) -> list[Category]:
    """Flat list in depth-first order (roots by position, children below)."""
    children = load_children(session, include_archived=include_archived)
    ordered: list[Category] = []

    def walk(parent_id: UUID | None) -> None:
        for category in children.get(parent_id, ()):
            ordered.append(category)
            walk(category.id)

    walk(None)
    return ordered


def source_counts(session: Session) -> dict[UUID, int]:
    """Distinct live (non-archived) sources per category, descendants included."""
    pairs = session.execute(
        select(source_categories.c.category_id, source_categories.c.source_id)
        .join(Source, Source.id == source_categories.c.source_id)
        .where(Source.is_archived.is_(false()))
    ).all()
    own: dict[UUID, set[UUID]] = defaultdict(set)
    for category_id, source_id in pairs:
        own[category_id].add(source_id)
    children = load_children(session, include_archived=True)

    def absorb(category_id: UUID) -> set[UUID]:
        total = set(own.get(category_id, ()))
        for child in children.get(category_id, ()):
            total |= absorb(child.id)
        own[category_id] = total
        return total

    for root in children.get(None, ()):
        absorb(root.id)
    return {category_id: len(ids) for category_id, ids in own.items()}


def category_tree(session: Session, *, include_archived: bool = False) -> list[CategoryTreeCounted]:
    """Nested tree with ``source_count`` on every node."""
    children = load_children(session, include_archived=include_archived)
    counts = source_counts(session)

    def build(category: Category) -> CategoryTreeCounted:
        return CategoryTreeCounted(
            **CategoryRead.model_validate(category).model_dump(),
            source_count=counts.get(category.id, 0),
            children=[build(child) for child in children.get(category.id, ())],
        )

    return [build(root) for root in children.get(None, ())]


def get_category(session: Session, category_id: UUID) -> Category | None:
    category: Category | None = session.get(Category, category_id)
    return category


def _check_slug_is_free(session: Session, slug: str, category_id: UUID | None = None) -> None:
    stmt = select(Category.id).where(Category.slug == slug)
    if category_id is not None:
        stmt = stmt.where(Category.id != category_id)
    if session.scalar(stmt) is not None:
        raise ApiError(409, f"A category with slug '{slug}' already exists", code="slug_taken")


def _parent_exists(session: Session, parent_id: UUID) -> bool:
    return session.get(Category, parent_id) is not None


def create_category(
    session: Session, data: CategoryCreate, *, actor: AuthContext | None = None
) -> Category:
    if data.parent_id is not None and not _parent_exists(session, data.parent_id):
        raise ApiError(404, "Parent category not found", code="parent_not_found")
    _check_slug_is_free(session, data.slug)
    category = Category(**data.model_dump())
    session.add(category)
    session.flush()
    session.refresh(category)
    if actor is not None:
        record_audit(
            session,
            "category.create",
            actor=actor,
            entity_type="category",
            entity_id=str(category.id),
            details={"slug": category.slug, "name": category.name},
        )
    return category


def update_category(session: Session, category: Category, data: CategoryUpdate) -> Category:
    """Apply the provided fields; refuses slug collisions and parent cycles."""
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is None and not Category.__table__.columns[key].nullable:
            raise ApiError(422, f"'{key}' cannot be null", code="validation_error")
    if "slug" in changes:
        _check_slug_is_free(session, str(changes["slug"]), category.id)
    new_parent: UUID | None = changes.get("parent_id")
    if new_parent is not None and new_parent != category.parent_id:
        if not _parent_exists(session, new_parent):
            raise ApiError(404, "Parent category not found", code="parent_not_found")
        rows = session.execute(select(Category.id, Category.parent_id)).all()
        children: dict[UUID, list[UUID]] = defaultdict(list)
        for category_id, parent_id in rows:
            if parent_id is not None:
                children[parent_id].append(category_id)
        subtree: set[UUID] = {category.id}
        stack = [category.id]
        while stack:
            current = stack.pop()
            for child in children[current]:
                if child not in subtree:
                    subtree.add(child)
                    stack.append(child)
        if new_parent in subtree:
            raise ApiError(
                400,
                "A category cannot be nested under itself or a descendant",
                code="category_cycle",
            )
    for key, value in changes.items():
        setattr(category, key, value)
    session.flush()
    session.refresh(category)
    return category


def archive_category(session: Session, category: Category) -> Category:
    """Hide the category from default listings; sources are untouched."""
    category.is_archived = True
    session.flush()
    session.refresh(category)
    return category


__all__ = [
    "archive_category",
    "category_tree",
    "create_category",
    "descendant_ids",
    "get_category",
    "list_categories",
    "source_counts",
    "update_category",
]
