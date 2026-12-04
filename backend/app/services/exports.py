"""Catalog exports: JSON / YAML documents and a Markdown zip.

Every format is a full catalog snapshot minus the private data of other
people: users, API tokens, other users' private notes and collections never
leave the database. Sources are written in the seed-schema shape (slug
categories and tags, ``homepage_url``) so a JSON or YAML export can be fed
straight back to ``POST /import/preview`` (the informational ``slug``,
``date_added`` and ``last_verified_at`` keys are silently ignored by the
importer).

The Markdown export is a zip of one file per row (``Sources/<slug>.md``,
``Categories/<slug>.md``, ``Workflows/<slug>.md``) plus a ``README.md``;
cross-references use ``[[slug]]`` wikilinks.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

import enum
import io
import json
import zipfile
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.errors import ApiError
from app.models import Category, Collection, PersonalNote, Source, User, Workflow
from app.schemas.exports import ExportCounts
from app.services.categories import descendant_ids
from app.services.collections import visible_collection
from app.services.imports import WRITABLE_FIELDS

__all__ = [
    "export_markdown_zip",
    "export_payload",
    "export_json",
    "export_yaml",
]


def _jsonable(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, enum.Enum):
        return value.value
    return value


# --------------------------------------------------------------------------
# Row serializers
# --------------------------------------------------------------------------


def _seed_entry(source: Source) -> dict[str, Any]:
    """One source in the seed-schema shape (import round-trip safe)."""
    entry: dict[str, Any] = {
        "slug": source.slug,
        "name": source.name,
        "homepage_url": source.homepage_url,
    }
    for column in Source.__table__.columns:
        if column.name not in WRITABLE_FIELDS:
            continue
        value = _jsonable(getattr(source, column.name))
        if value is not None:
            entry[column.name] = value
    entry["categories"] = [category.slug for category in source.categories]
    entry["tags"] = [tag.slug for tag in source.tags]
    entry["date_added"] = source.created_at.isoformat()
    if source.last_verified_at is not None:
        entry["last_verified_at"] = source.last_verified_at.isoformat()
    return entry


def _category_entry(category: Category, parent_slug: str | None) -> dict[str, Any]:
    return {
        "slug": category.slug,
        "name": category.name,
        "name_en": category.name_en,
        "description": category.description,
        "icon": category.icon,
        "position": category.position,
        "is_archived": category.is_archived,
        "parent_slug": parent_slug,
    }


def _workflow_entry(workflow: Workflow) -> dict[str, Any]:
    return {
        "slug": workflow.slug,
        "title": workflow.title,
        "objective": workflow.objective,
        "prerequisites": workflow.prerequisites,
        "difficulty_level": workflow.difficulty_level.value,
        "is_published": workflow.is_published,
        "position": workflow.position,
        "steps": [
            {
                "position": step.position,
                "title": step.title,
                "description": step.description,
                "recommended_source_ids": list(step.recommended_source_ids),
                "tips": step.tips,
                "precautions": step.precautions,
            }
            for step in workflow.steps
        ],
    }


def _collection_entry(collection: Collection) -> dict[str, Any]:
    return {
        "slug": collection.slug,
        "name": collection.name,
        "description": collection.description,
        "is_private": collection.is_private,
        "position": collection.position,
        "items": [
            {
                "source_slug": item.source.slug,
                "position": item.position,
                "note": item.note,
            }
            for item in collection.items
        ],
    }


def _note_entry(note: PersonalNote) -> dict[str, Any]:
    return {
        "title": note.title,
        "content": note.content,
        "is_private": note.is_private,
        "source_slug": note.source.slug if note.source is not None else None,
        "workflow_slug": note.workflow.slug if note.workflow is not None else None,
        "created_at": note.created_at.isoformat(),
        "updated_at": note.updated_at.isoformat(),
    }


# --------------------------------------------------------------------------
# Source selection
# --------------------------------------------------------------------------


def _selected_sources(
    session: Session,
    user: User,
    *,
    category_slug: str | None,
    collection_id: UUID | None,
) -> list[Source]:
    """Sources to export: the whole catalog, or one category subtree, or the
    sources of one visible collection."""
    if category_slug is not None and collection_id is not None:
        raise ApiError(
            422, "category_slug and collection_id are mutually exclusive", code="validation_error"
        )
    if collection_id is not None:
        collection = visible_collection(session, user, collection_id)
        return [item.source for item in collection.items]
    if category_slug is not None:
        if session.scalar(select(Category.id).where(Category.slug == category_slug)) is None:
            raise ApiError(404, "Category not found", code="category_not_found")
        ids = descendant_ids(session, category_slug)
        if not ids:  # pragma: no cover - the slug exists, so it has at least itself
            return []
        return list(
            session.scalars(
                select(Source)
                .where(Source.categories.any(Category.id.in_(ids)))
                .order_by(Source.slug)
            )
        )
    return list(session.scalars(select(Source).order_by(Source.slug)))


# --------------------------------------------------------------------------
# JSON / YAML payload
# --------------------------------------------------------------------------


def export_payload(
    session: Session,
    user: User,
    *,
    category_slug: str | None = None,
    collection_id: UUID | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """The full export document: sources (seed shape), categories, workflows,
    the caller's own notes and visible collections. Never users, tokens or
    anyone else's private notes or collections."""
    now = now or datetime.now(UTC)
    sources = _selected_sources(
        session, user, category_slug=category_slug, collection_id=collection_id
    )
    categories: list[Category] = list(session.scalars(select(Category).order_by(Category.slug)))
    by_id = {category.id: category for category in categories}
    workflows: list[Workflow] = list(
        session.scalars(
            select(Workflow).options(selectinload(Workflow.steps)).order_by(Workflow.slug)
        )
    )
    # Draft workflows are an administrator's concern; other callers only
    # ever see published ones (same rule as GET /workflows).
    if not user.is_admin:
        workflows = [workflow for workflow in workflows if workflow.is_published]
    collections: list[Collection] = list(
        session.scalars(
            select(Collection)
            .options(selectinload(Collection.items))
            .where(
                Collection.owner_id == user.id,
            )
            .order_by(Collection.slug)
        )
    ) + list(
        session.scalars(
            select(Collection)
            .options(selectinload(Collection.items))
            .where(Collection.is_private.is_(False), Collection.owner_id != user.id)
            .order_by(Collection.slug)
        )
    )
    notes: list[PersonalNote] = list(
        session.scalars(
            select(PersonalNote)
            .options(selectinload(PersonalNote.source), selectinload(PersonalNote.workflow))
            .where(PersonalNote.user_id == user.id)
            .order_by(PersonalNote.created_at)
        )
    )
    payload: dict[str, Any] = {
        "generated_at": now.isoformat(),
        "counts": ExportCounts(
            sources=len(sources),
            categories=len(categories),
            workflows=len(workflows),
            collections=len(collections),
            notes=len(notes),
        ).model_dump(),
        "sources": [_seed_entry(source) for source in sources],
        "categories": [
            _category_entry(
                category,
                by_id[category.parent_id].slug if category.parent_id in by_id else None,
            )
            for category in categories
        ],
        "workflows": [_workflow_entry(workflow) for workflow in workflows],
        "collections": [_collection_entry(collection) for collection in collections],
        "notes": [_note_entry(note) for note in notes],
    }
    return payload


def export_json(
    session: Session,
    user: User,
    *,
    category_slug: str | None = None,
    collection_id: UUID | None = None,
    now: datetime | None = None,
) -> str:
    return json.dumps(
        export_payload(
            session, user, category_slug=category_slug, collection_id=collection_id, now=now
        ),
        indent=2,
        ensure_ascii=False,
    )


def export_yaml(
    session: Session,
    user: User,
    *,
    category_slug: str | None = None,
    collection_id: UUID | None = None,
    now: datetime | None = None,
) -> str:
    return yaml.safe_dump(
        export_payload(
            session, user, category_slug=category_slug, collection_id=collection_id, now=now
        ),
        sort_keys=False,
        allow_unicode=True,
    )


# --------------------------------------------------------------------------
# Markdown zip
# --------------------------------------------------------------------------


def _frontmatter(fields: dict[str, Any]) -> str:
    """A YAML frontmatter block built from scalar / list values."""
    dumped = yaml.safe_dump(fields, sort_keys=False, allow_unicode=True)
    return f"---\n{dumped}---\n"


def _source_page(source: Source) -> str:
    frontmatter = _frontmatter(
        {
            "type": source.source_type.value,
            "category": [category.slug for category in source.categories],
            "tags": [tag.slug for tag in source.tags],
            "url": source.homepage_url,
            "pricing": source.pricing_model.value,
            "status": source.availability_status.value,
            "difficulty": source.difficulty_level.value,
            "last_verified": source.last_verified_at.isoformat()
            if source.last_verified_at is not None
            else None,
            "date_added": source.created_at.isoformat(),
        }
    )
    lines = [frontmatter, f"# {source.name}", ""]
    if source.description:
        lines.extend([source.description, ""])
    if source.detailed_description:
        lines.extend(["## Details", "", source.detailed_description, ""])
    if source.homepage_url:
        lines.extend(["## Website", "", source.homepage_url, ""])
    if source.categories:
        lines.extend(["## Categories", ""])
        lines.extend(f"- [[{category.slug}]] {category.name}" for category in source.categories)
        lines.append("")
    if source.tags:
        lines.extend(["## Tags", ""])
        lines.extend(f"- {tag.slug}" for tag in source.tags)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _category_page(category: Category, sources: Sequence[Source]) -> str:
    frontmatter = _frontmatter(
        {
            "type": "category",
            "name": category.name,
            "position": category.position,
            "parent": category.parent.slug if category.parent is not None else None,
        }
    )
    lines = [frontmatter, f"# {category.name}", ""]
    if category.description:
        lines.extend([category.description, ""])
    if sources:
        lines.extend(["## Sources", ""])
        lines.extend(f"- [[{source.slug}]] {source.name}" for source in sources)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _workflow_page(workflow: Workflow) -> str:
    status = "published" if workflow.is_published else "draft"
    frontmatter = _frontmatter(
        {
            "type": "workflow",
            "difficulty": workflow.difficulty_level.value,
            "status": status,
            "position": workflow.position,
        }
    )
    lines = [frontmatter, f"# {workflow.title}", ""]
    if workflow.objective:
        lines.extend(["## Objective", "", workflow.objective, ""])
    if workflow.prerequisites:
        lines.extend(["## Prerequisites", "", workflow.prerequisites, ""])
    for step in workflow.steps:
        lines.extend([f"## {step.position + 1}. {step.title}", ""])
        if step.description:
            lines.extend([step.description, ""])
        if step.recommended_source_ids:
            lines.extend(["Recommended sources:", ""])
            lines.extend(
                f"- [[{slug}]]" for slug in step.recommended_source_ids if isinstance(slug, str)
            )
            lines.append("")
        if step.tips:
            lines.extend([f"Tips: {step.tips}", ""])
        if step.precautions:
            lines.extend([f"Precautions: {step.precautions}", ""])
    return "\n".join(lines).rstrip() + "\n"


def _readme(counts: dict[str, int], generated_at: datetime) -> str:
    return (
        "# OpenINT Hub export\n"
        "\n"
        f"Generated at {generated_at.isoformat()}.\n"
        "\n"
        "Layout:\n"
        "\n"
        "- `Sources/<slug>.md`: one page per source, YAML frontmatter and\n"
        "  `[[slug]]` wikilinks to its categories.\n"
        "- `Categories/<slug>.md`: one page per category, linking its sources.\n"
        "- `Workflows/<slug>.md`: one page per workflow, linking the\n"
        "  recommended sources of every step.\n"
        "\n"
        "Contents:\n"
        "\n"
        f"- sources: {counts['sources']}\n"
        f"- categories: {counts['categories']}\n"
        f"- workflows: {counts['workflows']}\n"
        f"- collections: {counts['collections']}\n"
        f"- notes: {counts['notes']}\n"
    )


def export_markdown_zip(
    session: Session,
    user: User,
    *,
    category_slug: str | None = None,
    collection_id: UUID | None = None,
    now: datetime | None = None,
) -> bytes:
    """The Markdown export as a zip archive."""
    now = now or datetime.now(UTC)
    payload = export_payload(
        session, user, category_slug=category_slug, collection_id=collection_id, now=now
    )
    sources = _selected_sources(
        session, user, category_slug=category_slug, collection_id=collection_id
    )
    by_category: dict[UUID, list[Source]] = {}
    for source in sources:
        for category in source.categories:
            by_category.setdefault(category.id, []).append(source)
    categories: list[Category] = list(session.scalars(select(Category).order_by(Category.slug)))
    workflows: list[Workflow] = list(
        session.scalars(
            select(Workflow).options(selectinload(Workflow.steps)).order_by(Workflow.slug)
        )
    )
    if not user.is_admin:
        workflows = [workflow for workflow in workflows if workflow.is_published]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in _markdown_files(
            sources=sources,
            categories=categories,
            workflows=workflows,
            by_category=by_category,
            counts=dict(payload["counts"]),
            generated_at=now,
        ):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            archive.writestr(info, content)
    return buffer.getvalue()


def _markdown_files(
    *,
    sources: Sequence[Source],
    categories: Sequence[Category],
    workflows: Sequence[Workflow],
    by_category: dict[UUID, list[Source]],
    counts: dict[str, int],
    generated_at: datetime,
) -> list[tuple[str, str]]:
    """Every ``(archive path, page)`` of the Markdown export, deterministic."""
    files: list[tuple[str, str]] = [("README.md", _readme(counts, generated_at))]
    for category in sorted(categories, key=lambda item: item.slug):
        page = _category_page(category, by_category.get(category.id, []))
        files.append((f"Categories/{category.slug}.md", page))
    for source in sorted(sources, key=lambda item: item.slug):
        files.append((f"Sources/{source.slug}.md", _source_page(source)))
    for workflow in sorted(workflows, key=lambda item: item.slug):
        files.append((f"Workflows/{workflow.slug}.md", _workflow_page(workflow)))
    return files
