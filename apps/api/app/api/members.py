"""Members endpoint — workspace members (humans + agents) for the assignee picker."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Member
from app.schemas.auth import MemberSummary
from app.services.auth import get_current_member

router = APIRouter(prefix="/members", tags=["members"])


@router.get("", response_model=list[MemberSummary])
async def list_members(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[MemberSummary]:
    members = (
        (
            await session.execute(
                select(Member)
                .where(Member.workspace_id == current.workspace_id, Member.is_active.is_(True))
                .order_by(Member.kind, Member.display_name)
            )
        )
        .scalars()
        .all()
    )
    return [MemberSummary.model_validate(m) for m in members]
