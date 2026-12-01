"""Agent admin endpoints (human JWT). Create agent members and manage their API
keys. Keys are scoped to agents in the caller's workspace; the raw key is shown
exactly once (on issue/rotate)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import ApiKey, ManagedAgent, Member
from app.schemas.agent import (
    AgentCreate,
    AgentOut,
    KeyCreated,
    KeyIssueRequest,
    KeyOut,
)
from app.services.agent_keys import issue_key
from app.services.auth import get_current_member

router = APIRouter(prefix="/agents", tags=["agents"])


async def _get_agent_in_workspace(
    session: AsyncSession, agent_id: UUID, workspace_id: UUID
) -> Member:
    """Fetch an agent member scoped to the workspace, or 404. Guards every
    key operation against cross-workspace access."""
    agent = (
        await session.execute(
            select(Member).where(
                Member.id == agent_id,
                Member.workspace_id == workspace_id,
                Member.kind == "agent",
            )
        )
    ).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    return agent


async def _get_key_for_agent(
    session: AsyncSession, key_id: UUID, agent_id: UUID
) -> ApiKey:
    key = (
        await session.execute(
            select(ApiKey).where(ApiKey.id == key_id, ApiKey.agent_id == agent_id)
        )
    ).scalar_one_or_none()
    if key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    return key


@router.post("", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
async def create_agent(
    body: AgentCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AgentOut:
    agent = Member(
        workspace_id=current.workspace_id,
        kind="agent",
        display_name=body.display_name,
        is_active=True,
    )
    session.add(agent)
    await session.flush()
    await session.refresh(agent)
    return AgentOut(id=agent.id, display_name=agent.display_name, key_count=0)


@router.get("", response_model=list[AgentOut])
async def list_agents(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[AgentOut]:
    # Active-key count per agent via a left join (agents with no keys -> 0).
    rows = (
        await session.execute(
            select(Member, func.count(ApiKey.id))
            .outerjoin(
                ApiKey, (ApiKey.agent_id == Member.id) & (ApiKey.is_active.is_(True))
            )
            .where(Member.workspace_id == current.workspace_id, Member.kind == "agent")
            .where(~select(ManagedAgent.agent_id).where(ManagedAgent.agent_id == Member.id).exists())
            .group_by(Member.id)
            .order_by(Member.display_name)
        )
    ).all()
    return [
        AgentOut(id=agent.id, display_name=agent.display_name, key_count=count)
        for agent, count in rows
    ]


@router.post("/{agent_id}/keys", response_model=KeyCreated, status_code=status.HTTP_201_CREATED)
async def issue_agent_key(
    agent_id: UUID,
    body: KeyIssueRequest,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> KeyCreated:
    agent = await _get_agent_in_workspace(session, agent_id, current.workspace_id)
    if await session.get(ManagedAgent, agent_id) is not None:
        raise HTTPException(409, "Managed agents use their model connection")
    api_key, raw_key = await issue_key(session, agent=agent, scopes=body.scopes)
    # raw_key is returned ONCE here and never persisted/logged.
    return KeyCreated(id=api_key.id, raw_key=raw_key, prefix=api_key.prefix)


@router.get("/{agent_id}/keys", response_model=list[KeyOut])
async def list_agent_keys(
    agent_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[KeyOut]:
    agent = await _get_agent_in_workspace(session, agent_id, current.workspace_id)
    keys = (
        (
            await session.execute(
                select(ApiKey)
                .where(ApiKey.agent_id == agent.id)
                .order_by(ApiKey.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    # KeyOut omits key_hash + scopes' secret nature; never exposes the raw key.
    return [KeyOut.model_validate(k) for k in keys]


@router.post(
    "/{agent_id}/keys/{key_id}/rotate",
    response_model=KeyCreated,
    status_code=status.HTTP_201_CREATED,
)
async def rotate_agent_key(
    agent_id: UUID,
    key_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> KeyCreated:
    agent = await _get_agent_in_workspace(session, agent_id, current.workspace_id)
    old_key = await _get_key_for_agent(session, key_id, agent.id)

    # Deactivate the old key, issue a fresh one (same agent, carry the scopes).
    old_key.is_active = False
    old_key.rotated_at = func.now()
    new_key, raw_key = await issue_key(session, agent=agent, scopes=list(old_key.scopes or []))
    return KeyCreated(id=new_key.id, raw_key=raw_key, prefix=new_key.prefix)


@router.delete("/{agent_id}/keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent_key(
    agent_id: UUID,
    key_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    agent = await _get_agent_in_workspace(session, agent_id, current.workspace_id)
    key = await _get_key_for_agent(session, key_id, agent.id)
    # Soft-deactivate (the row stays for the audit trail / last_used history).
    key.is_active = False
    await session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
