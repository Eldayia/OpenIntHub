"""Investigation workflow endpoints (``/workflows``)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.api.errors import ApiError
from app.models import Workflow
from app.schemas.workflow import (
    WorkflowCreate,
    WorkflowPage,
    WorkflowRead,
    WorkflowUpdate,
)
from app.security.deps import AdminUser, require_scope
from app.security.tokens import AuthContext, Scope
from app.services import workflows as service

router = APIRouter(
    prefix="/workflows",
    tags=["workflows"],
    dependencies=[Depends(require_scope(Scope.SOURCES_READ))],
)
WorkflowReader = Annotated[AuthContext, Depends(require_scope(Scope.SOURCES_READ))]
WorkflowWriter = Annotated[AuthContext, Depends(require_scope(Scope.SOURCES_WRITE))]


def _may_see_drafts(context: AuthContext, include_unpublished: bool) -> bool:
    """Drafts answer only to an administrator carrying the ``admin`` scope
    (the ``require_admin`` semantics, not just ``user.is_admin``)."""
    return include_unpublished and context.is_admin and context.has_scope(Scope.ADMIN)


async def _load_workflow(
    session: DbSession, context: AuthContext, slug: str, *, include_unpublished: bool
) -> Workflow:
    """One workflow by slug; drafts only answer to an administrator who
    asked for them."""
    workflow = await session.run_sync(
        service.get_workflow_by_slug,
        slug,
        include_unpublished=_may_see_drafts(context, include_unpublished),
    )
    if workflow is None:
        raise ApiError(404, "Workflow not found", code="workflow_not_found")
    return workflow


@router.get("", response_model=WorkflowPage, summary="List workflows")
async def list_workflows(
    session: DbSession,
    context: WorkflowReader,
    include_unpublished: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
) -> WorkflowPage:
    """Published workflows by position; drafts appear only for an
    administrator who passes ``include_unpublished=true``."""
    items, total = await session.run_sync(
        service.list_workflows,
        include_unpublished=_may_see_drafts(context, include_unpublished),
        page=page,
        per_page=per_page,
    )
    return WorkflowPage(
        items=[WorkflowRead.model_validate(workflow) for workflow in items],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.get("/{slug}", response_model=WorkflowRead, summary="One workflow")
async def get_workflow(
    slug: str,
    session: DbSession,
    context: WorkflowReader,
    include_unpublished: Annotated[bool, Query()] = False,
) -> WorkflowRead:
    """Every step carries its recommended sources, resolved from their slugs
    or ids."""
    workflow = await _load_workflow(session, context, slug, include_unpublished=include_unpublished)
    return await session.run_sync(service.workflow_payload, workflow)


@router.post("", response_model=WorkflowRead, status_code=201, summary="Create a workflow")
async def create_workflow(
    payload: WorkflowCreate, admin: AdminUser, context: WorkflowWriter, session: DbSession
) -> WorkflowRead:
    """Administrator only; steps are stored in list order."""
    workflow = await session.run_sync(service.create_workflow, payload, actor=context)
    return await session.run_sync(service.workflow_payload, workflow)


@router.patch("/{slug}", response_model=WorkflowRead, summary="Update a workflow")
async def update_workflow(
    slug: str,
    payload: WorkflowUpdate,
    admin: AdminUser,
    context: WorkflowWriter,
    session: DbSession,
) -> WorkflowRead:
    """Administrator only; providing ``steps`` replaces them all."""
    workflow = await _load_workflow(session, context, slug, include_unpublished=True)
    updated = await session.run_sync(service.update_workflow, workflow, payload, actor=context)
    return await session.run_sync(service.workflow_payload, updated)


@router.delete("/{slug}", status_code=204, summary="Delete a workflow")
async def delete_workflow(
    slug: str, admin: AdminUser, context: WorkflowWriter, session: DbSession
) -> None:
    """Administrator only; the steps go with the workflow."""
    workflow = await _load_workflow(session, context, slug, include_unpublished=True)
    await session.run_sync(service.delete_workflow, workflow, actor=context)
