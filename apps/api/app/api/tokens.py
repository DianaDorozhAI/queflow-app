"""Personal access tokens (human JWT) — issue / list / revoke a durable,
revocable credential for the caller that authenticates to the full human REST
API with no browser session and no expiry. The raw token is returned **once**
at creation; only its hash is stored."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Member, PersonalAccessToken
from app.schemas.agent import PatCreate, PatCreated, PatOut
from app.services import personal_tokens
from app.services.auth import get_current_member

router = APIRouter(prefix="/me/tokens", tags=["tokens"])


@router.post("", response_model=PatCreated, status_code=status.HTTP_201_CREATED)
async def create_token(
    body: PatCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PatCreated:
    """Issue a durable access token for the caller. The ``raw_token`` in the
    response is shown only here — store it now; it can't be retrieved again."""
    pat, raw = await personal_tokens.issue_token(session, member=current, name=body.name)
    return PatCreated(id=pat.id, raw_token=raw, prefix=pat.prefix, name=pat.name)


@router.get("", response_model=list[PatOut])
async def list_tokens(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[PatOut]:
    rows = (
        (
            await session.execute(
                select(PersonalAccessToken)
                .where(PersonalAccessToken.member_id == current.id)
                .order_by(PersonalAccessToken.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [PatOut.model_validate(r) for r in rows]


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_token(
    token_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Revoke one of the caller's tokens (soft — kept for the audit trail, but
    ``is_active=False`` so it no longer authenticates). 404 if it isn't yours."""
    pat = (
        await session.execute(
            select(PersonalAccessToken).where(
                PersonalAccessToken.id == token_id,
                PersonalAccessToken.member_id == current.id,
            )
        )
    ).scalar_one_or_none()
    if pat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found")
    pat.is_active = False
    await session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
