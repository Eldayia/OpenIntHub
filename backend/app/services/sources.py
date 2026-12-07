"""Source catalog operations: listing with filters and sorting, create /
update / archive, revision snapshots and revert, verification jobs.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``. The seed loader (``app.services.seeding``) writes
rows directly and bypasses everything here.
"""

from __future__ import annotations

import enum
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Enum as SaEnum
from sqlalchemy import asc, case, desc, false, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from app.api.errors import ApiError
from app.models import (
    Category,
    DiscoveryOrigin,
    JobQueue,
    MaintenanceStatus,
    PricingStatus,
    Source,
    SourceRevision,
    Tag,
)
from app.schemas.source import (
    SortDirection,
    SourceCreate,
    SourceFilters,
    SourceSort,
    SourceUpdate,
)
from app.security.audit import record_audit
from app.security.tokens import AuthContext
from app.services.categories import descendant_ids
from app.services.seeding import slugify

VERIFY_JOB_TYPE = "verify_http"
LINK_FIELDS = {"category_ids", "tag_ids"}
# Columns a payload may set; ``revert`` restores exactly these plus is_archived.
EDITABLE_FIELDS: tuple[str, ...] = tuple(
    field for field in SourceCreate.model_fields if field not in LINK_FIELDS
)
ENUM_FILTERS = (
    "pricing_model",
    "availability_status",
    "maintenance_status",
    "verification_status",
    "pricing_status",
    "difficulty_level",
    "source_type",
    "discovery_origin",
)
BOOL_FILTERS = (
    "open_source",
    "self_hostable",
    "account_required",
    "api_available",
    "free_api_available",
)
# ``sort=maintenance_status`` follows the lifecycle, not the alphabetical order.
MAINTENANCE_ORDER = case(
    {
        MaintenanceStatus.MAINTAINED: 0,
        MaintenanceStatus.STALE: 1,
        MaintenanceStatus.ABANDONED: 2,
        MaintenanceStatus.ARCHIVED: 3,
    },
    value=Source.maintenance_status,
    else_=4,
)
SORT_COLUMNS: dict[str, Any] = {
    "name": Source.name,
    "created_at": Source.created_at,
    "updated_at": Source.updated_at,
    "popularity_score": Source.popularity_score,
    "last_verified_at": Source.last_verified_at,
    "maintenance_status": MAINTENANCE_ORDER,
}


# --------------------------------------------------------------------------
# Listing
# --------------------------------------------------------------------------


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def source_conditions(session: Session, filters: SourceFilters) -> list[ColumnElement[bool]]:
    """``WHERE`` clauses shared by the list query and its count."""
    conditions: list[ColumnElement[bool]] = [Source.is_archived.is_(bool(filters.is_archived))]
    if not filters.include_paid:
        conditions.append(Source.pricing_status != PricingStatus.PAID_ONLY)
    if filters.q and filters.q.strip():
        pattern = f"%{_escape_like(filters.q.strip())}%"
        conditions.append(
            or_(
                Source.name.ilike(pattern, escape="\\"),
                Source.description.ilike(pattern, escape="\\"),
                Source.homepage_url.ilike(pattern, escape="\\"),
            )
        )
    if filters.category_slug:
        ids = descendant_ids(session, filters.category_slug)
        conditions.append(Source.categories.any(Category.id.in_(ids)) if ids else false())
    if filters.tag:
        conditions.append(Source.tags.any(Tag.slug == filters.tag))
    for name in ENUM_FILTERS:
        value = getattr(filters, name)
        if value is not None:
            conditions.append(getattr(Source, name) == value)
    for name in BOOL_FILTERS:
        value = getattr(filters, name)
        if value is not None:
            conditions.append(getattr(Source, name).is_(value))
    return conditions


def list_sources(
    session: Session,
    filters: SourceFilters,
    *,
    page: int,
    per_page: int,
    sort: SourceSort = "name",
    direction: SortDirection = "asc",
) -> tuple[list[Source], int]:
    """One page of sources matching ``filters`` plus the total count."""
    conditions = source_conditions(session, filters)
    total: int = session.scalar(select(func.count()).select_from(Source).where(*conditions)) or 0
    column = SORT_COLUMNS[sort]
    order = desc(column) if direction == "desc" else asc(column)
    # Keep the order deterministic: the name (or the id) breaks ties.
    tie_breakers: tuple[Any, ...] = (
        (Source.id,) if sort == "name" else (Source.name.asc(), Source.id)
    )
    stmt = (
        select(Source)
        .where(*conditions)
        .order_by(order, *tie_breakers)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    items: list[Source] = list(session.execute(stmt).scalars())
    return items, total


def get_source(session: Session, source_id: UUID) -> Source | None:
    source: Source | None = session.get(Source, source_id)
    return source


def unique_slug(session: Session, name: str) -> str:
    """Slug derived from ``name``, suffixed ``-2``, ``-3``... when taken."""
    base = slugify(name)[:160]
    taken = set(session.scalars(select(Source.slug).where(Source.slug.like(f"{base}%"))).all())
    if base not in taken:
        return base
    index = 2
    while f"{base[:155]}-{index}" in taken:
        index += 1
    return f"{base[:155]}-{index}"


# --------------------------------------------------------------------------
# Category and tag links
# --------------------------------------------------------------------------


def _load_categories(session: Session, ids: Sequence[UUID]) -> list[Category]:
    wanted = list(dict.fromkeys(ids))
    if not wanted:
        return []
    found: list[Category] = list(session.scalars(select(Category).where(Category.id.in_(wanted))))
    by_id = {category.id: category for category in found}
    missing = [str(category_id) for category_id in wanted if category_id not in by_id]
    if missing:
        raise ApiError(
            422, f"Unknown category id(s): {', '.join(missing)}", code="unknown_category"
        )
    return [by_id[category_id] for category_id in wanted]


def _load_tags(session: Session, ids: Sequence[UUID]) -> list[Tag]:
    wanted = list(dict.fromkeys(ids))
    if not wanted:
        return []
    found: list[Tag] = list(session.scalars(select(Tag).where(Tag.id.in_(wanted))))
    by_id = {tag.id: tag for tag in found}
    missing = [str(tag_id) for tag_id in wanted if tag_id not in by_id]
    if missing:
        raise ApiError(422, f"Unknown tag id(s): {', '.join(missing)}", code="unknown_tag")
    return [by_id[tag_id] for tag_id in wanted]


def _links_by_slug[T: Category | Tag](
    session: Session, model: type[T], slugs: Sequence[str]
) -> list[T]:
    """Rows whose slug is in ``slugs``, in ``slugs`` order; unknown are skipped
    (a category may have been renamed or deleted since the snapshot)."""
    wanted = list(dict.fromkeys(slugs))
    if not wanted:
        return []
    found: list[T] = list(session.scalars(select(model).where(model.slug.in_(wanted))))
    by_slug = {item.slug: item for item in found}
    return [by_slug[slug] for slug in wanted if slug in by_slug]


# --------------------------------------------------------------------------
# Write operations
# --------------------------------------------------------------------------


def _flush_and_refresh(session: Session, source: Source) -> None:
    session.flush()
    session.refresh(source)


def create_source(
    session: Session, data: SourceCreate, *, actor: AuthContext | None = None
) -> Source:
    slug = unique_slug(session, data.name)
    values = data.model_dump(exclude=LINK_FIELDS)
    source = Source(
        slug=slug,
        added_by=actor.user.id if actor is not None else None,
        discovery_origin=DiscoveryOrigin.MANUAL,
        **values,
    )
    # In the session before the links are set: a backref event on a pending
    # object leaves the flush half-done (SAWarning, then lost links).
    session.add(source)
    source.categories = _load_categories(session, data.category_ids)
    source.tags = _load_tags(session, data.tag_ids)
    _flush_and_refresh(session, source)
    write_revision(session, source, actor=actor, reason="created")
    if actor is not None:
        record_audit(
            session,
            "source.create",
            actor=actor,
            entity_type="source",
            entity_id=str(source.id),
            details={"slug": source.slug, "name": source.name},
        )
    return source


def update_source(
    session: Session, source: Source, data: SourceUpdate, *, actor: AuthContext
) -> Source:
    """Apply the effective changes, flag the row as ``user_modified`` (the seed
    loader then leaves it alone) and snapshot a new revision; re-sending the
    current values is a no-op."""
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    category_ids = changes.pop("category_ids", None)
    tag_ids = changes.pop("tag_ids", None)
    for key, value in changes.items():
        if value is None and not Source.__table__.columns[key].nullable:
            raise ApiError(422, f"'{key}' cannot be null", code="validation_error")
    # The edit form re-sends every field on each save: keep only the effective
    # changes, or an untouched save would flag the row as user-modified (and
    # detach it from the seed loader's future updates).
    changes = {key: value for key, value in changes.items() if getattr(source, key) != value}
    if category_ids is not None:
        current_ids = {category.id for category in source.categories}
        if set(category_ids) == current_ids:
            category_ids = None
    if tag_ids is not None:
        current_ids = {tag.id for tag in source.tags}
        if set(tag_ids) == current_ids:
            tag_ids = None
    if not changes and category_ids is None and tag_ids is None:
        return source
    was_archived = source.is_archived
    for key, value in changes.items():
        setattr(source, key, value)
    if changes.get("maintenance_status") == MaintenanceStatus.ARCHIVED and not source.is_archived:
        # Archiving through the maintenance status hides the source too.
        source.is_archived = True
        changes["is_archived"] = True
    elif not source.is_archived and source.maintenance_status is MaintenanceStatus.ARCHIVED:
        # Un-archiving through PATCH restores a neutral maintenance status.
        source.maintenance_status = MaintenanceStatus.UNKNOWN
    if category_ids is not None:
        source.categories = _load_categories(session, category_ids)
    if tag_ids is not None:
        source.tags = _load_tags(session, tag_ids)
    source.user_modified = True
    _flush_and_refresh(session, source)
    write_revision(session, source, actor=actor)
    if changes.get("is_archived") is not None and source.is_archived != was_archived:
        action = "source.unarchive" if was_archived else "source.archive"
    else:
        action = "source.update"
    record_audit(
        session,
        action,
        actor=actor,
        entity_type="source",
        entity_id=str(source.id),
        details={"fields": sorted(changes)},
    )
    return source


def archive_source(session: Session, source: Source, *, actor: AuthContext) -> Source:
    """Hide a source from default listings (idempotent)."""
    if source.is_archived:
        return source
    source.is_archived = True
    source.maintenance_status = MaintenanceStatus.ARCHIVED
    source.user_modified = True
    _flush_and_refresh(session, source)
    write_revision(session, source, actor=actor, reason="archived")
    record_audit(
        session,
        "source.archive",
        actor=actor,
        entity_type="source",
        entity_id=str(source.id),
        details={"slug": source.slug},
    )
    return source


def revert_source(
    session: Session, source: Source, revision: SourceRevision, *, actor: AuthContext
) -> Source:
    """Restore the editable fields of ``revision`` and record a new revision."""
    data = revision.data
    for name in EDITABLE_FIELDS:
        if name in data:
            setattr(source, name, _column_value(Source.__table__.columns[name], data[name]))
    if "is_archived" in data:
        source.is_archived = bool(data["is_archived"])
    if source.is_archived:
        source.maintenance_status = MaintenanceStatus.ARCHIVED
    elif source.maintenance_status is MaintenanceStatus.ARCHIVED:
        source.maintenance_status = MaintenanceStatus.UNKNOWN
    category_slugs = [slug for slug in data.get("categories", []) if isinstance(slug, str)]
    tag_slugs = [slug for slug in data.get("tags", []) if isinstance(slug, str)]
    source.categories = _links_by_slug(session, Category, category_slugs)
    source.tags = _links_by_slug(session, Tag, tag_slugs)
    source.user_modified = True
    _flush_and_refresh(session, source)
    created = write_revision(
        session, source, actor=actor, reason=f"Reverted to revision {revision.revision}"
    )
    record_audit(
        session,
        "source.revert",
        actor=actor,
        entity_type="source",
        entity_id=str(source.id),
        details={"restored": revision.revision, "revision": created.revision},
    )
    return source


def _column_value(column: ColumnElement[Any], value: Any) -> Any:
    if value is None:
        return None
    if isinstance(column.type, SaEnum) and isinstance(value, str):
        enum_class = column.type.enum_class
        if enum_class is not None:
            return enum_class(value)
    return value


def enqueue_verification(session: Session, source: Source) -> JobQueue:
    """Queue an HTTP check for ``source``; the worker picks it up."""
    job = JobQueue(job_type=VERIFY_JOB_TYPE, payload={"source_id": str(source.id)})
    session.add(job)
    session.flush()
    return job


# --------------------------------------------------------------------------
# Revisions
# --------------------------------------------------------------------------


def _jsonable(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, enum.Enum):
        return value.value
    return value


def snapshot_source(source: Source) -> dict[str, Any]:
    """Every column of ``source`` as JSON, plus category and tag slugs."""
    data: dict[str, Any] = {}
    for column in Source.__table__.columns:
        if column.name != "search_vector":
            data[column.name] = _jsonable(getattr(source, column.name))
    data["categories"] = [category.slug for category in source.categories]
    data["tags"] = [tag.slug for tag in source.tags]
    return data


def write_revision(
    session: Session,
    source: Source,
    *,
    actor: AuthContext | None = None,
    reason: str | None = None,
) -> SourceRevision:
    current: int = (
        session.scalar(
            select(func.max(SourceRevision.revision)).where(SourceRevision.source_id == source.id)
        )
        or 0
    )
    revision = SourceRevision(
        source_id=source.id,
        revision=current + 1,
        data=snapshot_source(source),
        changed_by=actor.user.email if actor is not None else None,
        change_reason=reason,
    )
    session.add(revision)
    session.flush()
    return revision


def list_revisions(session: Session, source: Source) -> list[SourceRevision]:
    """Snapshots of ``source``, newest first."""
    stmt = (
        select(SourceRevision)
        .where(SourceRevision.source_id == source.id)
        .order_by(SourceRevision.revision.desc())
    )
    revisions: list[SourceRevision] = list(session.scalars(stmt))
    return revisions


def get_revision(session: Session, source: Source, revision_id: UUID) -> SourceRevision | None:
    revision: SourceRevision | None = session.get(SourceRevision, revision_id)
    if revision is None or revision.source_id != source.id:
        return None
    return revision


__all__ = [
    "EDITABLE_FIELDS",
    "VERIFY_JOB_TYPE",
    "archive_source",
    "create_source",
    "enqueue_verification",
    "get_revision",
    "get_source",
    "list_revisions",
    "list_sources",
    "revert_source",
    "snapshot_source",
    "source_conditions",
    "unique_slug",
    "update_source",
    "write_revision",
]
