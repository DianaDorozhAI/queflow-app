"""Agent task API (agent API-key auth). The agent lists its assigned work,
reads task context (session + activity log), claims a task, and reports events.

Every route is scoped to the authenticated agent: it can only see and act on
tasks where it is the assignee, within its own workspace."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import AgentActivity, AgentSession, Task
from app.schemas.agent import (
    AgentEventRequest,
    AgentEventResponse,
    AgentSessionOut,
    AgentTaskDetail,
)
from app.schemas.attachment import AttachmentOut
from app.schemas.task import CommentCreate, CommentOut, TaskOut
from app.services import agent_dispatch
from app.services import attachments as attachments_svc
from app.services.agent_keys import CurrentAgent
from app.services.tasks import serialize_task

# Statuses considered "closed" — excluded from the default agent work list.
_CLOSED_STATUSES = ("done", "awaiting_review")

router = APIRouter(prefix="/agent/tasks", tags=["agent-tasks"])


@router.get("", response_model=list[TaskOut])
async def list_agent_tasks(
    agent: CurrentAgent,
    session: Annotated[AsyncSession, Depends(get_session)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> list[TaskOut]:
    """Tasks assigned to this agent in its workspace. Defaults to open work
    (not done/awaiting_review); ``?status=`` narrows to one status."""
    stmt = select(Task).where(
        Task.workspace_id == agent.workspace_id,
        Task.assignee_id == agent.id,
        Task.is_deleted.is_(False),
    )
    if status_filter is not None:
        stmt = stmt.where(Task.status == status_filter)
    else:
        stmt = stmt.where(Task.status.not_in(_CLOSED_STATUSES))
    stmt = stmt.order_by(Task.board_order, Task.created_at)

    tasks = (await session.execute(stmt)).scalars().all()
    return [await serialize_task(session, t) for t in tasks]


@router.get("/{task_id}", response_model=AgentTaskDetail)
async def get_agent_task(
    task_id: UUID,
    agent: CurrentAgent,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AgentTaskDetail:
    """Task + its latest session for this agent + the session's activity log,
    so the agent can pick up context before acting."""
    task = await agent_dispatch.get_assigned_task(session, task_id=task_id, agent=agent)
    task_out = await serialize_task(session, task)

    agent_session = (
        await session.execute(
            select(AgentSession)
            .where(AgentSession.task_id == task.id, AgentSession.agent_id == agent.id)
            .order_by(AgentSession.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    activities: list[AgentActivity] = []
    if agent_session is not None:
        activities = list(
            (
                await session.execute(
                    select(AgentActivity)
                    .where(AgentActivity.session_id == agent_session.id)
                    .order_by(AgentActivity.created_at)
                )
            )
            .scalars()
            .all()
        )

    return AgentTaskDetail(
        task=task_out,
        session=AgentSessionOut.model_validate(agent_session) if agent_session else None,
        activities=activities,  # validated by AgentActivityOut (from_attributes)
    )


@router.post("/{task_id}/claim", response_model=AgentSessionOut)
async def claim_agent_task(
    task_id: UUID,
    agent: CurrentAgent,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AgentSessionOut:
    """Atomically claim the task. Idempotent — re-claiming returns the existing
    active session. 403 if the task isn't assigned to this agent, 404 if it's
    absent/cross-workspace."""
    task = await agent_dispatch.get_assigned_task(session, task_id=task_id, agent=agent)
    agent_session = await agent_dispatch.claim_task(session, task=task, agent=agent)
    return AgentSessionOut.model_validate(agent_session)


@router.post("/{task_id}/events", response_model=AgentEventResponse)
async def post_agent_event(
    task_id: UUID,
    body: AgentEventRequest,
    agent: CurrentAgent,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AgentEventResponse:
    """Record an agent event (thought/action/progress/question/blocker/done),
    advance the session state, and notify the reporter on question/blocker/done.
    Requires the task to have been claimed first."""
    task = await agent_dispatch.get_assigned_task(session, task_id=task_id, agent=agent)
    activity, session_state = await agent_dispatch.record_event(
        session, task=task, agent=agent, event_type=body.type, body=body.body
    )
    return AgentEventResponse(activity=activity, session_state=session_state)


# --- Task thread (two-way chat: read human replies, post messages) ----------
@router.get("/{task_id}/comments", response_model=list[CommentOut])
async def list_agent_task_comments(
    task_id: UUID,
    agent: CurrentAgent,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[CommentOut]:
    """The task's shared discussion thread (human + agent messages), oldest
    first — the same thread humans see at ``GET /tasks/{id}/comments``. This is
    where the agent reads a human's answer to a question it asked. Scoped to a
    task assigned to this agent (403 if it isn't, 404 if it's absent/cross-
    workspace)."""
    task = await agent_dispatch.get_assigned_task(session, task_id=task_id, agent=agent)
    rows = await agent_dispatch.list_thread(session, task_id=task.id)
    return [CommentOut.model_validate(c) for (c, _name, _kind) in rows]


@router.post(
    "/{task_id}/comments",
    response_model=CommentOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_agent_task_comment(
    task_id: UUID,
    body: CommentCreate,
    agent: CurrentAgent,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CommentOut:
    """Post a message from the agent into the task's shared thread — the same
    thread humans read. Use it to answer a human's question, ask one, or add
    context. Needs no prior claim (it's a chat message, not a session event).
    Scoped to a task assigned to this agent."""
    task = await agent_dispatch.get_assigned_task(session, task_id=task_id, agent=agent)
    comment = await agent_dispatch.post_message(session, task=task, agent=agent, body=body.body)
    return CommentOut.model_validate(comment)


@router.get("/{task_id}/attachments", response_model=list[AttachmentOut])
async def list_agent_task_attachments(
    task_id: UUID,
    agent: CurrentAgent,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[AttachmentOut]:
    """Attachments on a task assigned to this agent (metadata only; fetch bytes
    via ``/download`` or the MCP ``read_attachment`` tool)."""
    await agent_dispatch.get_assigned_task(session, task_id=task_id, agent=agent)
    rows = await attachments_svc.list_for_task(session, task_id)
    return [AttachmentOut.model_validate(a) for a in rows]


@router.get("/{task_id}/attachments/{attachment_id}/download")
async def download_agent_task_attachment(
    task_id: UUID,
    attachment_id: UUID,
    agent: CurrentAgent,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Stream an attachment's bytes for a task assigned to this agent. The MCP
    ``read_attachment`` tool is the vision-native path; this REST route serves
    runner-style agents and direct downloads."""
    await agent_dispatch.get_assigned_task(session, task_id=task_id, agent=agent)
    att = await attachments_svc.get_for_task(session, task_id, attachment_id)
    return await attachments_svc.download_response(att)
