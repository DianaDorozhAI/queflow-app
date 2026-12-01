"""Agent-dispatch domain logic: claim a task, record events, drive the
``AgentSession`` state machine, and fire notifications to the task reporter.

Auth/scoping note: the routers resolve the agent from its API key and call
:func:`get_assigned_task`, which enforces that the task is **assigned to that
agent** and in the agent's **workspace** (404 if absent/cross-workspace, 403 if
it exists but belongs to someone else). Every other function here assumes that
check already passed."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import AgentActivity, AgentSession, Comment, Member, Task
from app.services import notifications
from app.services import task_events as task_events_svc

# Wire event type -> stored ``agent_activity.type``. The activity vocabulary is
# fixed by the model's CHECK constraint
# (thought/action/progress/elicitation/response/blocker/error — see
# app.models.agent.ACTIVITY_TYPES), which we must not change. Two events are
# renamed to fit it: ``question`` -> ``elicitation`` (called out in the
# contract) and ``done`` -> ``response`` (the agent's terminal response; the
# "doneness" itself is carried by the session/task state transition below, so
# no model change is needed). The rest pass through unchanged.
_EVENT_TO_ACTIVITY = {
    "thought": "thought",
    "action": "action",
    "progress": "progress",
    "question": "elicitation",
    "blocker": "blocker",
    "done": "response",
}

# Events that move the session into "waiting on a human".
_AWAITING_INPUT_EVENTS = {"question", "blocker"}

# Statuses a claim promotes to ``in_progress`` (an untouched task starting work).
_CLAIMABLE_FROM = {"backlog", "todo"}

# Events that notify the task reporter, and whether the alert is silent.
# question/blocker need attention (sound on); done is an FYI (silent).
_NOTIFY_SILENT = {"question": False, "blocker": False, "done": True}


async def get_assigned_task(session: AsyncSession, *, task_id: UUID, agent: Member) -> Task:
    """Fetch a non-deleted task that is assigned to ``agent`` in ``agent``'s
    workspace.

    * Not found / different workspace / deleted -> 404 (don't leak existence).
    * Exists in-workspace but assigned to someone else -> 403.
    """
    task = (
        await session.execute(
            select(Task).where(
                Task.id == task_id,
                Task.workspace_id == agent.workspace_id,
                Task.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    if task.assignee_id != agent.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Task is not assigned to this agent"
        )
    return task


async def _active_session_for(
    session: AsyncSession, *, task_id: UUID, agent_id: UUID
) -> AgentSession | None:
    """The agent's current non-terminal session on a task, if any.

    A session is reusable while ``active`` or ``awaiting_input``; ``done`` /
    ``error`` / ``stale`` are terminal and a fresh claim starts a new run.
    """
    return (
        await session.execute(
            select(AgentSession)
            .where(
                AgentSession.task_id == task_id,
                AgentSession.agent_id == agent_id,
                AgentSession.state.in_(("active", "awaiting_input")),
            )
            .order_by(AgentSession.created_at.desc())
            # Defensive: without a DB-level uniqueness guarantee on non-locking
            # backends, a race could leave >1 matching row; take the newest and
            # avoid a MultipleResultsFound 500.
            .limit(1)
        )
    ).scalar_one_or_none()


def _supports_row_locking(session: AsyncSession) -> bool:
    """``SELECT ... FOR UPDATE`` is a Postgres feature. SQLite (the test
    backend) has no row locks, and emitting one against the shared in-memory
    ``StaticPool`` connection upsets subsequent statements — so we skip it
    there. The test suite is single-threaded, so the guarded read below is still
    correct without the lock."""
    return session.bind is not None and session.bind.dialect.name == "postgresql"


async def claim_task(session: AsyncSession, *, task: Task, agent: Member) -> AgentSession:
    """Atomically claim ``task`` for ``agent``.

    Idempotent: a re-claim returns the existing active session and does not
    append a second "claimed" activity. On a first claim it creates an
    ``active`` session, promotes a backlog/todo task to ``in_progress``, and
    records a ``claimed`` action.

    Concurrency: on Postgres we ``SELECT ... FOR UPDATE`` the **task row** first
    so two simultaneous first-claims serialize on it — locking the (possibly
    nonexistent) session row wouldn't stop both racers from inserting a session.
    """
    if _supports_row_locking(session):
        await session.execute(select(Task.id).where(Task.id == task.id).with_for_update())

    existing = await _active_session_for(session, task_id=task.id, agent_id=agent.id)
    if existing is not None:
        return existing

    agent_session = AgentSession(task_id=task.id, agent_id=agent.id, state="active")
    session.add(agent_session)
    await session.flush()  # assign agent_session.id

    if task.status in _CLAIMABLE_FROM:
        old_status = task.status
        task.status = "in_progress"
        # Journal the agent-driven status change (claim promotes the task).
        await task_events_svc.record_event(
            session,
            workspace_id=task.workspace_id,
            task_id=task.id,
            actor_id=agent.id,
            kind="status_changed",
            field="status",
            old=old_status,
            new=task.status,
        )

    session.add(
        AgentActivity(session_id=agent_session.id, type="action", body="claimed")
    )
    await session.flush()
    await session.refresh(agent_session)
    return agent_session


async def _latest_session(
    session: AsyncSession, *, task_id: UUID, agent_id: UUID
) -> AgentSession | None:
    return (
        await session.execute(
            select(AgentSession)
            .where(AgentSession.task_id == task_id, AgentSession.agent_id == agent_id)
            .order_by(AgentSession.created_at.desc())
            .limit(1)  # newest run; guard against MultipleResultsFound (see above)
        )
    ).scalar_one_or_none()


async def _resolve_reporter(session: AsyncSession, task: Task) -> Member | None:
    if task.reporter_id is None:
        return None
    return (
        await session.execute(select(Member).where(Member.id == task.reporter_id))
    ).scalar_one_or_none()


async def record_event(
    session: AsyncSession,
    *,
    task: Task,
    agent: Member,
    event_type: str,
    body: str | None,
    channel: notifications.NotificationChannel | None = None,
) -> tuple[AgentActivity, str]:
    """Record an agent event against the task's current session, advance the
    session state machine, and (for question/blocker/done) notify the reporter.

    Requires an active session — i.e. the agent must have claimed the task first
    (409 otherwise). Returns the created activity and the resulting session
    state.

    Transitions:
      * ``question`` / ``blocker`` -> session ``awaiting_input``
      * ``done`` -> session ``done``; task -> ``awaiting_review`` **only if it's
        still ``in_progress``** (so a human who moved it to review/done/etc.
        meanwhile isn't silently overwritten)
      * others leave the session ``active``
    """
    agent_session = await _latest_session(session, task_id=task.id, agent_id=agent.id)
    if agent_session is None or agent_session.state in ("done", "error", "stale"):
        # No live run to attach to — the agent must claim (or re-claim) first.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No active session; claim the task before sending events",
        )

    activity = AgentActivity(
        session_id=agent_session.id,
        type=_EVENT_TO_ACTIVITY[event_type],
        body=body,
    )
    session.add(activity)

    if event_type in _AWAITING_INPUT_EVENTS:
        agent_session.state = "awaiting_input"
    elif event_type == "done":
        agent_session.state = "done"
        # Only auto-advance a task the agent is still actively working. If a
        # human moved it elsewhere (review, done, back to todo, ...), respect
        # that and leave the status alone.
        if task.status == "in_progress":
            task.status = "awaiting_review"
            # Journal the agent-driven status change (done → awaiting_review).
            await task_events_svc.record_event(
                session,
                workspace_id=task.workspace_id,
                task_id=task.id,
                actor_id=agent.id,
                kind="status_changed",
                field="status",
                old="in_progress",
                new="awaiting_review",
            )

    await session.flush()
    await session.refresh(activity)

    if event_type in _NOTIFY_SILENT:
        await _notify_reporter(
            session, task=task, agent=agent, event_type=event_type, body=body, channel=channel
        )

    return activity, agent_session.state


async def _notify_reporter(
    session: AsyncSession,
    *,
    task: Task,
    agent: Member,
    event_type: str,
    body: str | None,
    channel: notifications.NotificationChannel | None,
) -> None:
    """Best-effort: build the message and hand it to the dispatcher (which
    resolves the reporter's channel and never raises)."""
    reporter = await _resolve_reporter(session, task)
    text = _format_notification(agent=agent, task=task, event_type=event_type, body=body)
    await notifications.dispatch_to_member(
        session,
        member=reporter,
        event=event_type,
        text=text,
        silent=_NOTIFY_SILENT[event_type],
        channel=channel,
    )


def _format_notification(*, agent: Member, task: Task, event_type: str, body: str | None) -> str:
    headline = {
        "question": f"{agent.display_name} has a question on “{task.title}”",
        "blocker": f"{agent.display_name} is blocked on “{task.title}”",
        "done": f"{agent.display_name} finished “{task.title}” — ready for review",
    }[event_type]
    return f"{headline}\n\n{body}" if body else headline


# --- Task thread (two-way human <-> agent chat) -----------------------------
# The agent side of the task's discussion thread. The thread is the SAME
# ``comment`` rows humans post/read at ``GET|POST /tasks/{id}/comments`` — not a
# parallel agent-only stream — so a human's answer to an ``ask_question`` and the
# agent's reply live in one conversation. Chatting needs no ``AgentSession``
# (unlike ``record_event``): posting a message is lighter than the claim/report
# state machine, so an agent can answer or ask without first claiming.


async def list_thread(
    session: AsyncSession, *, task_id: UUID
) -> list[tuple[Comment, str | None, str | None]]:
    """The task's discussion thread, oldest-first, each row paired with its
    author's ``(display_name, kind)`` resolved via an OUTER join — so a message
    whose author was removed still lists (null author). Same rows the human
    endpoint serves; the caller shapes them per surface (REST ``CommentOut`` vs
    the MCP dict)."""
    author = aliased(Member)
    stmt = (
        select(Comment, author.display_name, author.kind)
        .outerjoin(author, author.id == Comment.author_id)
        .where(Comment.task_id == task_id)
        .order_by(Comment.created_at, Comment.id)
    )
    return [(c, name, kind) for (c, name, kind) in (await session.execute(stmt)).all()]


async def post_message(
    session: AsyncSession,
    *,
    task: Task,
    agent: Member,
    body: str,
    channel: notifications.NotificationChannel | None = None,
) -> Comment:
    """Append an agent-authored message to ``task``'s shared thread and give the
    task's reporter a silent heads-up that the agent posted — the "ping" that
    makes the thread feel live.

    No active session is required (see the module note). Scoping (the task is
    assigned to ``agent``) is the caller's responsibility via
    :func:`get_assigned_task`. Notification is best-effort and never notifies the
    agent about its own message."""
    comment = Comment(task_id=task.id, author_id=agent.id, body=body)
    session.add(comment)
    await session.flush()
    await session.refresh(comment)

    reporter = await _resolve_reporter(session, task)
    if reporter is not None and reporter.id != agent.id:
        headline = f"{agent.display_name} posted on “{task.title}”"
        text = f"{headline}\n\n{body}" if body else headline
        await notifications.dispatch_to_member(
            session, member=reporter, event="message", text=text, silent=True, channel=channel
        )
    return comment
