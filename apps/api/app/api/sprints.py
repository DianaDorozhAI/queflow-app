"""Sprint endpoints: list (per product), create, patch, delete, close, burndown.

A sprint is the time frame a task is planned into — the band the roadmap draws
above its time axis, and what the board filters to by default. The rules live in
``app.services.sprints``; this module is the HTTP surface over them.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Member, Sprint
from app.schemas.sprint import (
    SprintBurndown,
    SprintClose,
    SprintCreate,
    SprintOut,
    SprintPatch,
)
from app.services.auth import get_current_member
from app.services.crm import assert_company_in_workspace
from app.services.sprints import (
    assert_product_in_workspace,
    assert_single_active,
    burndown,
    close_sprint,
    compute_stats,
    detach_tasks,
    get_owned_sprint,
    validate_state,
)

router = APIRouter(prefix="/sprints", tags=["sprints"])


class SprintCloseResult(BaseModel):
    """What closing did — the count is reported rather than assumed, so the UI
    can say "4 unfinished tasks moved" instead of implying nothing was left."""

    sprint: SprintOut
    moved_tasks: int
    moved_to_sprint_id: UUID | None = None


async def _serialize(session: AsyncSession, sprint: Sprint) -> SprintOut:
    out = SprintOut.model_validate(sprint)
    out.stats = await compute_stats(session, sprint.id)
    return out


@router.get("", response_model=list[SprintOut])
async def list_sprints(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    product_id: Annotated[UUID | None, Query()] = None,
    company_id: Annotated[UUID | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
) -> list[SprintOut]:
    """Sprints of the caller's workspace, newest window first. Each carries its
    stats so the panel and the roadmap band render without a second round-trip."""
    stmt = select(Sprint).where(Sprint.workspace_id == current.workspace_id)
    if product_id is not None:
        stmt = stmt.where(Sprint.product_id == product_id)
    if company_id is not None:
        stmt = stmt.where(Sprint.company_id == company_id)
    if state is not None:
        validate_state(state)
        stmt = stmt.where(Sprint.state == state)
    stmt = stmt.order_by(Sprint.starts_on.desc(), Sprint.name)

    sprints = (await session.execute(stmt)).scalars().all()
    return [await _serialize(session, s) for s in sprints]


@router.post("", response_model=SprintOut, status_code=status.HTTP_201_CREATED)
async def create_sprint(
    body: SprintCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SprintOut:
    await assert_product_in_workspace(session, body.product_id, current.workspace_id)
    if body.company_id is not None:
        await assert_company_in_workspace(session, body.company_id, current.workspace_id)

    state = body.state or "planned"
    validate_state(state)
    if state == "active":
        await assert_single_active(session, product_id=body.product_id)

    sprint = Sprint(
        workspace_id=current.workspace_id,
        product_id=body.product_id,
        company_id=body.company_id,
        name=body.name,
        goal=body.goal,
        starts_on=body.starts_on,
        ends_on=body.ends_on,
        state=state,
        capacity_hours=body.capacity_hours,
    )
    session.add(sprint)
    await session.flush()
    await session.refresh(sprint)
    return await _serialize(session, sprint)


@router.get("/{sprint_id}", response_model=SprintOut)
async def get_sprint(
    sprint_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SprintOut:
    sprint = await get_owned_sprint(session, sprint_id, current.workspace_id)
    return await _serialize(session, sprint)


@router.patch("/{sprint_id}", response_model=SprintOut)
async def update_sprint(
    sprint_id: UUID,
    body: SprintPatch,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SprintOut:
    sprint = await get_owned_sprint(session, sprint_id, current.workspace_id)
    fields_set = body.model_fields_set
    if body.company_id is not None:
        await assert_company_in_workspace(session, body.company_id, current.workspace_id)

    if "state" in fields_set:
        if body.state is None:
            raise HTTPException(status_code=422, detail="Sprint state must be set")
        validate_state(body.state)
        if body.state == "closed" and sprint.state != "closed":
            raise HTTPException(status_code=422, detail="Close the sprint using its close action")
        if body.state == "active":
            await assert_single_active(
                session, product_id=sprint.product_id, exclude_id=sprint.id
            )

    # Validate the resulting window, not just the sent half: moving only the
    # start past the existing end must be refused before it is written.
    starts_on = body.starts_on if "starts_on" in fields_set and body.starts_on else sprint.starts_on
    ends_on = body.ends_on if "ends_on" in fields_set and body.ends_on else sprint.ends_on
    if ends_on < starts_on:
        raise HTTPException(status_code=422, detail="Sprint end date is before its start date")

    for key in fields_set:
        setattr(sprint, key, getattr(body, key))

    # Reopening a closed sprint clears the closing stamp, so "closed on" never
    # shows a date for a sprint that is running again.
    if sprint.state != "closed":
        sprint.closed_at = None

    await session.flush()
    await session.refresh(sprint)
    return await _serialize(session, sprint)


@router.post("/{sprint_id}/close", response_model=SprintCloseResult)
async def close(
    sprint_id: UUID,
    body: SprintClose,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SprintCloseResult:
    """Close the sprint and move every unfinished task out of it — into the
    sprint named by ``move_to_sprint_id``, or back to the backlog when it is
    null. Leaving work inside a closed sprint would hide it from both boards."""
    sprint = await get_owned_sprint(session, sprint_id, current.workspace_id)
    moved, target_id = await close_sprint(
        session,
        sprint=sprint,
        move_to_sprint_id=body.move_to_sprint_id,
        workspace_id=current.workspace_id,
    )
    await session.refresh(sprint)
    return SprintCloseResult(
        sprint=await _serialize(session, sprint),
        moved_tasks=moved,
        moved_to_sprint_id=target_id,
    )


@router.get("/{sprint_id}/burndown", response_model=SprintBurndown)
async def get_burndown(
    sprint_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SprintBurndown:
    """Remaining estimated hours per day, reconstructed from the task journal.
    Tasks without an estimate are excluded and counted separately."""
    sprint = await get_owned_sprint(session, sprint_id, current.workspace_id)
    return await burndown(session, sprint)


@router.delete("/{sprint_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_sprint(
    sprint_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Hard-delete a sprint. Its tasks are not deleted — they are detached first
    and return to the backlog."""
    sprint = await get_owned_sprint(session, sprint_id, current.workspace_id)
    await detach_tasks(session, sprint.id)
    await session.delete(sprint)
    await session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
