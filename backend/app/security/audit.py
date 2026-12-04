"""Audit trail rows (``AuditLog``). Rows are only ever inserted."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.models import AuditLog

if TYPE_CHECKING:
    from uuid import UUID

    from app.security.tokens import AuthContext


def record_audit(
    session: Session,
    action: str,
    *,
    actor: AuthContext | None = None,
    user_id: UUID | None = None,
    ip: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append one audit entry; ``actor`` fills the user, token and IP columns."""
    entry = AuditLog(
        user_id=actor.user.id if actor is not None else user_id,
        token_id=actor.token_id if actor is not None else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
        ip=actor.ip if actor is not None else ip,
    )
    session.add(entry)
    return entry
