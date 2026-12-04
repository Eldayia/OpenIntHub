"""API token endpoints (``/tokens``), administrator only."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import DbSession
from app.schemas.auth import TokenCreate, TokenCreated, TokenRead
from app.security.audit import record_audit
from app.security.deps import AdminUser, require_admin
from app.services.users import (
    create_api_token,
    list_api_tokens,
    revoke_api_token,
)

router = APIRouter(prefix="/tokens", tags=["tokens"], dependencies=[Depends(require_admin)])


@router.get("", response_model=list[TokenRead], summary="API tokens of the current user")
async def list_tokens(session: DbSession, context: AdminUser) -> list[TokenRead]:
    tokens = await session.run_sync(list_api_tokens, context.user)
    return [TokenRead.model_validate(token) for token in tokens]


@router.post(
    "",
    response_model=TokenCreated,
    status_code=201,
    summary="Create an API token (secret shown once)",
)
async def create_token(
    payload: TokenCreate, context: AdminUser, session: DbSession
) -> TokenCreated:
    token, plaintext = await session.run_sync(create_api_token, payload, user=context.user)
    await session.run_sync(
        record_audit,
        "token.create",
        actor=context,
        entity_type="api_token",
        entity_id=str(token.id),
        details={"name": token.name, "scopes": list(token.scopes)},
    )
    return TokenCreated(token=plaintext, **TokenRead.model_validate(token).model_dump())


@router.post("/{token_id}/revoke", response_model=TokenRead, summary="Revoke an API token")
async def revoke_token(token_id: UUID, context: AdminUser, session: DbSession) -> TokenRead:
    token = await session.run_sync(revoke_api_token, context.user, token_id)
    await session.run_sync(
        record_audit,
        "token.revoke",
        actor=context,
        entity_type="api_token",
        entity_id=str(token.id),
        details={"name": token.name},
    )
    return TokenRead.model_validate(token)
