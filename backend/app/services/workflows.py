"""Investigation workflows: published listing, slug lookup with the
recommended sources resolved, create / update (steps replaced in list
order) and delete.

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import Source, Workflow, WorkflowStep
from app.schemas.source import SourceListItem
from app.schemas.workflow import (
    WorkflowCreate,
    WorkflowRead,
    WorkflowStepCreate,
    WorkflowStepRead,
    WorkflowUpdate,
)
from app.security.audit import record_audit
from app.security.tokens import AuthContext

__all__ = [
    "create_workflow",
    "delete_workflow",
    "get_workflow_by_slug",
    "list_workflows",
    "resolve_recommended_sources",
    "update_workflow",
    "workflow_payload",
]


def list_workflows(
    session: Session,
    *,
    include_unpublished: bool = False,
    page: int = 1,
    per_page: int = 25,
) -> tuple[list[Workflow], int]:
    """Workflows by position; drafts (``is_published=False``) are only
    listed for administrators."""
    conditions: list[Any] = [] if include_unpublished else [Workflow.is_published.is_(true())]
    total: int = session.scalar(select(func.count()).select_from(Workflow).where(*conditions)) or 0
    stmt = (
        select(Workflow)
        .where(*conditions)
        .order_by(Workflow.position, Workflow.title)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    items: list[Workflow] = list(session.scalars(stmt))
    return items, total


def get_workflow_by_slug(
    session: Session, slug: str, *, include_unpublished: bool = False
) -> Workflow | None:
    """One workflow by slug; drafts are only found for administrators."""
    workflow = session.scalars(select(Workflow).where(Workflow.slug == slug)).first()
    if workflow is None:
        return None
    if not workflow.is_published and not include_unpublished:
        return None
    return workflow


def resolve_recommended_sources(session: Session, identifiers: Any) -> list[Source]:
    """Sources referenced by ``recommended_source_ids`` (source slugs, or
    UUID strings), in order; unknown references are skipped."""
    values = [value for value in identifiers or [] if isinstance(value, str) and value]
    if not values:
        return []
    by_slug = {
        source.slug: source
        for source in session.scalars(select(Source).where(Source.slug.in_(values)))
    }
    resolved: list[Source] = []
    for value in values:
        source = by_slug.get(value)
        if source is None:
            try:
                source = session.get(Source, UUID(value))
            except ValueError:
                source = None
        if source is not None and source not in resolved:
            resolved.append(source)
    return resolved


def workflow_payload(session: Session, workflow: Workflow) -> WorkflowRead:
    """``WorkflowRead`` with every step's recommended sources resolved."""
    steps: list[WorkflowStepRead] = []
    for step in workflow.steps:
        resolved = [
            SourceListItem.model_validate(source)
            for source in resolve_recommended_sources(session, step.recommended_source_ids)
        ]
        steps.append(
            WorkflowStepRead(
                **WorkflowStepRead.model_validate(step).model_dump(exclude={"recommended_sources"}),
                recommended_sources=resolved,
            )
        )
    return WorkflowRead(
        id=workflow.id,
        slug=workflow.slug,
        title=workflow.title,
        objective=workflow.objective,
        prerequisites=workflow.prerequisites,
        difficulty_level=workflow.difficulty_level,
        is_published=workflow.is_published,
        position=workflow.position,
        created_at=workflow.created_at,
        updated_at=workflow.updated_at,
        steps=steps,
    )


def _assert_free_slug(session: Session, slug: str, current: UUID | None = None) -> None:
    taken = session.scalars(
        select(Workflow.id).where(Workflow.slug == slug, Workflow.id != current)
    ).first()
    if taken is not None:
        raise ApiError(409, "This slug is already taken", code="slug_taken")


def _append_steps(workflow: Workflow, steps: list[WorkflowStepCreate]) -> None:
    """Steps in list order: the position is the list index."""
    for position, step in enumerate(steps):
        workflow.steps.append(
            WorkflowStep(
                position=position,
                title=step.title,
                description=step.description,
                recommended_source_ids=list(step.recommended_source_ids),
                tips=step.tips,
                precautions=step.precautions,
            )
        )


def create_workflow(session: Session, data: WorkflowCreate, *, actor: AuthContext) -> Workflow:
    _assert_free_slug(session, data.slug)
    workflow = Workflow(
        slug=data.slug,
        title=data.title,
        objective=data.objective,
        prerequisites=data.prerequisites,
        difficulty_level=data.difficulty_level,
        is_published=data.is_published,
        position=data.position,
    )
    _append_steps(workflow, list(data.steps))
    session.add(workflow)
    session.flush()
    record_audit(
        session,
        "workflow.create",
        actor=actor,
        entity_type="workflow",
        entity_id=str(workflow.id),
        details={"slug": workflow.slug, "steps": len(workflow.steps)},
    )
    return workflow


def update_workflow(
    session: Session, workflow: Workflow, data: WorkflowUpdate, *, actor: AuthContext
) -> Workflow:
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    steps = changes.pop("steps", None)
    if "slug" in changes and changes["slug"] and changes["slug"] != workflow.slug:
        _assert_free_slug(session, str(changes["slug"]), current=workflow.id)
    for key, value in changes.items():
        if value is None and not Workflow.__table__.columns[key].nullable:
            raise ApiError(422, f"'{key}' cannot be null", code="validation_error")
        setattr(workflow, key, value)
    steps_replaced = steps is not None
    if steps_replaced:
        workflow.steps.clear()
        _append_steps(workflow, [WorkflowStepCreate.model_validate(step) for step in steps])
    if not changes and not steps_replaced:
        return workflow
    session.flush()
    record_audit(
        session,
        "workflow.update",
        actor=actor,
        entity_type="workflow",
        entity_id=str(workflow.id),
        details={"fields": sorted(changes), "steps_replaced": steps_replaced},
    )
    return workflow


def delete_workflow(session: Session, workflow: Workflow, *, actor: AuthContext) -> None:
    details = {"slug": workflow.slug, "steps": len(workflow.steps)}
    session.delete(workflow)
    session.flush()
    record_audit(
        session,
        "workflow.delete",
        actor=actor,
        entity_type="workflow",
        entity_id=str(workflow.id),
        details=details,
    )
