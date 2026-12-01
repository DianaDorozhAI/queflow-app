"""Member notification channels (human JWT). A member registers where to be
notified — e.g. their Telegram chat_id — so the dispatcher can reach them when
an agent raises a question/blocker or finishes a task."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Member, MemberChannel
from app.schemas.agent import ChannelCreate, ChannelOut
from app.services.auth import get_current_member

router = APIRouter(prefix="/me/channels", tags=["channels"])


@router.post("", response_model=ChannelOut, status_code=status.HTTP_201_CREATED)
async def add_channel(
    body: ChannelCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ChannelOut:
    """Register (or update) the caller's channel of a given type. Re-posting the
    same channel type updates the address rather than stacking duplicates."""
    existing = (
        await session.execute(
            select(MemberChannel).where(
                MemberChannel.member_id == current.id,
                MemberChannel.channel == body.channel,
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        existing.address = body.address
        await session.flush()
        await session.refresh(existing)
        return ChannelOut.model_validate(existing)

    channel = MemberChannel(
        member_id=current.id,
        channel=body.channel,
        address=body.address,
    )
    session.add(channel)
    await session.flush()
    await session.refresh(channel)
    return ChannelOut.model_validate(channel)


@router.get("", response_model=list[ChannelOut])
async def list_channels(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[ChannelOut]:
    channels = (
        (
            await session.execute(
                select(MemberChannel)
                .where(MemberChannel.member_id == current.id)
                .order_by(MemberChannel.channel)
            )
        )
        .scalars()
        .all()
    )
    return [ChannelOut.model_validate(c) for c in channels]
