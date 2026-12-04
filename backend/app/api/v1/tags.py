"""Tag endpoints (``/tags``)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import DbSession
from app.schemas.category import TagCreate, TagRead, TagWithCount
from app.security.deps import AdminUser, require_scope
from app.security.tokens import Scope
from app.services import tags as service

router = APIRouter(
    prefix="/tags",
    tags=["tags"],
    dependencies=[Depends(require_scope(Scope.SOURCES_READ))],
)


@router.get("", response_model=list[TagWithCount], summary="Tags with live source counts")
async def list_tags(session: DbSession) -> list[TagWithCount]:
    pairs = await session.run_sync(service.list_tags)
    return [
        TagWithCount(**TagRead.model_validate(tag).model_dump(), source_count=count)
        for tag, count in pairs
    ]


@router.post("", response_model=TagWithCount, status_code=201, summary="Create a tag")
async def create_tag(payload: TagCreate, _: AdminUser, session: DbSession) -> TagWithCount:
    tag = await session.run_sync(service.create_tag, payload)
    return TagWithCount(**TagRead.model_validate(tag).model_dump(), source_count=0)
