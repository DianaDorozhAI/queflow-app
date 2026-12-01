"""Workspace activity-journal feed.

``GET /events`` — every task change in the caller's workspace, newest-first,
with optional filters (``kind``, ``actor_id``, ``task_id``) and pagination.
Workspace-scoped via the current member, so there is no cross-workspace leak.

Per-task history lives at ``GET /tasks/{id}/events`` (see ``app.api.tasks``);
both share ``task_events.list_events`` (one JOIN, no N+1).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Member
from app.schemas.task_event import TaskEventOut
from app.services import task_events as task_events_svc
from app.services.auth import get_current_member

router = APIRouter(prefix="/events", tags=["journal"])


@router.get("", response_model=list[TaskEventOut])
async def list_workspace_events(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    kind: Annotated[str | None, Query()] = None,
    actor_id: Annotated[UUID | None, Query()] = None,
    task_id: Annotated[UUID | None, Query()] = None,
) -> list[TaskEventOut]:
    """The workspace's task-activity feed (newest-first), scoped to the caller's
    workspace. ``kind`` / ``actor_id`` / ``task_id`` narrow the feed."""
    return await task_events_svc.list_events(
        session,
        workspace_id=current.workspace_id,
        task_id=task_id,
        kind=kind,
        actor_id=actor_id,
        limit=limit,
        offset=offset,
    )
