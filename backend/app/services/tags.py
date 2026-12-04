"""Tag operations: listing with live source counts, creation.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import false, func, select
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import Source, Tag, source_tags
from app.schemas.category import TagCreate
from app.services.seeding import slugify


def list_tags(session: Session) -> list[tuple[Tag, int]]:
    """All tags with their number of live sources, most used first."""
    counts: dict[UUID, int] = dict(
        session.execute(
            select(source_tags.c.tag_id, func.count())
            .join(Source, Source.id == source_tags.c.source_id)
            .where(Source.is_archived.is_(false()))
            .group_by(source_tags.c.tag_id)
        ).all()
    )
    tags: list[Tag] = list(session.scalars(select(Tag).order_by(Tag.name)))
    pairs = [(tag, int(counts.get(tag.id, 0))) for tag in tags]
    return sorted(pairs, key=lambda pair: (-pair[1], pair[0].name))


def create_tag(session: Session, data: TagCreate) -> Tag:
    name = data.name.strip()
    if not name:
        raise ApiError(422, "'name' cannot be blank", code="validation_error")
    slug = data.slug or slugify(name)
    if session.scalar(select(Tag.id).where(Tag.slug == slug)) is not None:
        raise ApiError(409, f"A tag with slug '{slug}' already exists", code="slug_taken")
    tag = Tag(slug=slug, name=name)
    session.add(tag)
    session.flush()
    return tag
