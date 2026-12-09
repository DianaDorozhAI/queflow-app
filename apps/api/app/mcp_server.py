"""QueviFlow MCP server — the agent task lifecycle exposed as MCP tools.

MCP-native agents (Claude Code / the Claude Agent SDK) connect here directly and
see their QueviFlow work as tools, with no runner glue. This module is a **thin
wrapper** over the existing service layer (``app.services.agent_dispatch`` +
``app.services.agent_keys``) — it must not duplicate domain logic. Every tool is
scoped to the calling agent, resolved from its QueviFlow API key, with the *same*
authorization as the REST agent API (an agent may only see/act on tasks assigned
to it within its own workspace).

Transport: Streamable HTTP, mounted at ``/mcp`` on the FastAPI app (see
``app.main``). Auth: the client sends its key as ``X-API-Key: qf_...`` (or
``Authorization: Bearer qf_...``); we resolve it with the same
``agent_keys.authenticate_key`` the REST path uses — no new auth surface.

DB sessions come from an **injectable factory** (`set_session_factory`) defaulting
to the app's ``SessionLocal``. The dev-SQLite launcher swaps in its own SQLite
``async_sessionmaker`` so ``scripts/dev_sqlite_server.py`` serves REST + working
MCP on SQLite with no Postgres (see ``set_session_factory`` callers there).

Attachments / vision: ``get_task`` lists a task's attachments, and
``read_attachment`` returns an image attachment as inline image content — so an
MCP-native agent can *see* a screenshot attached to a bug via vision. Non-image
attachments are fetched over REST (``GET /agent/tasks/{id}/attachments/...``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.utilities.types import Image
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database import SessionLocal
from app.models import AgentActivity, AgentSession, Member, Sprint, Task
from app.services import agent_dispatch, attachments
from app.services.agent_keys import authenticate_key
from app.services.tasks import serialize_task

# --- Injectable DB session factory -----------------------------------------
# A single seam so prod (Postgres ``SessionLocal``) and the dev-SQLite launcher
# (its own SQLite sessionmaker) share one code path. Tools acquire sessions only
# through ``get_session_factory()`` — never by importing ``SessionLocal``
# directly — so swapping the factory reroutes every tool at once.
_session_factory: async_sessionmaker[AsyncSession] = SessionLocal


def set_session_factory(factory: async_sessionmaker[AsyncSession]) -> None:
    """Override the ``async_sessionmaker`` MCP tools use to open DB sessions.

    Called by the dev-SQLite launcher (and tests) to point the MCP tools at the
    same SQLite engine the REST routes use under their dependency override.
    """
    global _session_factory
    _session_factory = factory


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """The session factory currently in effect (defaults to ``SessionLocal``)."""
    return _session_factory


@asynccontextmanager
async def _open_session() -> AsyncIterator[AsyncSession]:
    """Yield a transactional session with the same commit/rollback contract as
    the FastAPI ``get_session`` dependency: commit on clean exit, roll back on
    any exception. (We can't reuse ``get_session`` itself — it's bound to the
    app's engine; this honours the injected factory.)"""
    async with get_session_factory()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# --- Auth: resolve the calling agent from the request headers ---------------
def _extract_raw_key() -> str | None:
    """Pull the QueviFlow API key from the active HTTP request.

    Accepts ``X-API-Key: qf_...`` (preferred) or ``Authorization: Bearer qf_...``.
    ``get_http_headers`` lower-cases names and returns ``{}`` when there is no
    HTTP request, so this is safe to call from any transport.
    """
    headers = get_http_headers()
    api_key = headers.get("x-api-key")
    if api_key:
        return api_key.strip()

    authorization = headers.get("authorization", "")
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        return credentials.strip()
    return None


async def _current_agent(session: AsyncSession) -> Member:
    """Authenticate the request's API key to an agent ``Member`` or raise.

    Mirrors ``agent_keys.get_current_agent`` (the REST dependency) but surfaces
    failure as an MCP ``ToolError`` (the MCP equivalent of a 401) since there is
    no FastAPI dependency layer here.
    """
    raw_key = _extract_raw_key()
    if not raw_key:
        raise ToolError(
            "Missing API key. Send your QueviFlow agent key as the 'X-API-Key' "
            "header (or 'Authorization: Bearer qf_...')."
        )
    agent = await authenticate_key(session, raw_key)
    if agent is None:
        raise ToolError("Invalid or revoked API key.")
    return agent


def _as_tool_error(exc: HTTPException) -> ToolError:
    """Translate the service layer's ``HTTPException`` (404/403/409) into an MCP
    ``ToolError`` carrying the same human-readable detail — the agent sees a
    clear message instead of an opaque 500."""
    return ToolError(str(exc.detail))


# --- The MCP server + tools -------------------------------------------------
mcp: FastMCP = FastMCP(
    name="QueviFlow",
    instructions=(
        "QueviFlow task queue for the authenticated agent. Start with "
        "`list_my_tasks` to see assigned work, `get_task` for full context, then "
        "`claim_task` before reporting any progress. Use `post_progress` for "
        "updates, `ask_question` when you need a human decision, `report_blocker` "
        "when you're stuck, and `mark_done` when the task is ready for review. "
        "Use `read_thread` to read the task's conversation (a human's answer to "
        "your `ask_question` shows up there) and `post_message` to reply in it. "
        "You can only see and act on tasks assigned to you."
    ),
)


@mcp.tool
async def list_my_tasks(status: str | None = None) -> list[dict]:
    """List tasks assigned to you in your workspace.

    By default returns your open/claimable work (excludes tasks already done or
    awaiting review). Pass ``status`` (e.g. ``"in_progress"``, ``"todo"``,
    ``"awaiting_review"``) to filter to a single status.

    Returns a list of ``{id, title, type_key, status, priority, area_path,
    sprint, start_date, due_date, estimate_hours}``, where ``sprint`` is the
    name of the sprint the task is planned into (``null`` = backlog) and
    ``start_date`` is its planned start (``null`` = not planned yet, which is
    not the same as starting today). Use the ``id`` with the other tools.
    """
    async with _open_session() as session:
        agent = await _current_agent(session)

        stmt = select(Task).where(
            Task.workspace_id == agent.workspace_id,
            Task.assignee_id == agent.id,
            Task.is_deleted.is_(False),
        )
        if status is not None:
            stmt = stmt.where(Task.status == status)
        else:
            # Same "open work" default as GET /agent/tasks.
            stmt = stmt.where(Task.status.not_in(("done", "awaiting_review")))
        stmt = stmt.order_by(Task.board_order, Task.created_at)

        tasks = (await session.execute(stmt)).scalars().all()

        # Resolve sprint names in one query — an agent reads "S-32", not a UUID.
        sprint_ids = {t.sprint_id for t in tasks if t.sprint_id is not None}
        sprint_names: dict[UUID, str] = {}
        if sprint_ids:
            rows = (
                await session.execute(
                    select(Sprint.id, Sprint.name).where(Sprint.id.in_(sprint_ids))
                )
            ).all()
            sprint_names = {sid: name for sid, name in rows}

        out = []
        for t in tasks:
            full = await serialize_task(session, t)
            out.append(
                {
                    "id": str(full.id),
                    "title": full.title,
                    "type_key": full.type_key,
                    "status": full.status,
                    "priority": full.priority,
                    "area_path": full.area_path,
                    "sprint": sprint_names.get(t.sprint_id) if t.sprint_id else None,
                    "start_date": full.start_date.isoformat() if full.start_date else None,
                    "due_date": full.due_date.isoformat() if full.due_date else None,
                    "estimate_hours": (
                        float(full.estimate_hours) if full.estimate_hours is not None else None
                    ),
                }
            )
        return out


@mcp.tool
async def get_task(task_id: str) -> dict:
    """Get one task assigned to you, with your latest session and its activity log.

    Use this to load full context (description, current session state, the
    chronological activity timeline, and any attachments) before acting. Returns
    ``{task, session, activities, attachments, thread}`` where ``session`` is
    ``null`` until you ``claim_task`` and ``thread`` is the task's discussion
    (human + agent messages). Each attachment carries ``{id, filename, mime,
    size_bytes, is_image}``; call ``read_attachment`` on an ``is_image`` one to
    see it via vision.

    Errors if the task isn't assigned to you (or doesn't exist in your workspace).
    """
    async with _open_session() as session:
        agent = await _current_agent(session)
        try:
            task = await agent_dispatch.get_assigned_task(
                session, task_id=_parse_uuid(task_id), agent=agent
            )
        except HTTPException as exc:
            raise _as_tool_error(exc) from exc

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

        att_rows = await attachments.list_for_task(session, task.id)
        thread_rows = await agent_dispatch.list_thread(session, task_id=task.id)

        return {
            "task": task_out.model_dump(mode="json"),
            "session": (
                {"id": str(agent_session.id), "state": agent_session.state}
                if agent_session is not None
                else None
            ),
            "activities": [
                {
                    "type": a.type,
                    "body": a.body,
                    "created_at": a.created_at.isoformat() if a.created_at else None,
                }
                for a in activities
            ],
            "attachments": [
                {
                    "id": str(a.id),
                    "filename": a.filename,
                    "mime": a.mime,
                    "size_bytes": a.size_bytes,
                    "is_image": attachments.is_image(a.mime),
                }
                for a in att_rows
            ],
            "thread": [
                {
                    "author": author_name,
                    "author_kind": author_kind,
                    "body": c.body,
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                }
                for (c, author_name, author_kind) in thread_rows
            ],
        }


@mcp.tool
async def read_attachment(task_id: str, attachment_id: str) -> Image:
    """View an **image** attachment on a task assigned to you — returned as inline
    image content so you can actually *see* it via vision (e.g. a screenshot
    attached to a bug report).

    Discover attachments first with ``get_task``: its ``attachments`` list gives
    each ``id``, ``filename``, ``mime`` and ``is_image``. This tool serves images
    (png/jpeg/webp/gif); for non-image files (text/pdf) download them via REST
    ``GET /agent/tasks/{task_id}/attachments/{attachment_id}/download`` instead.

    Errors if the task or attachment isn't yours, or the attachment isn't an image.
    """
    async with _open_session() as session:
        agent = await _current_agent(session)
        try:
            task = await agent_dispatch.get_assigned_task(
                session, task_id=_parse_uuid(task_id), agent=agent
            )
            att = await attachments.get_for_task(
                session, task.id, _parse_uuid(attachment_id)
            )
            if not attachments.is_image(att.mime):
                raise ToolError(
                    f"Attachment '{att.filename}' ({att.mime or 'unknown type'}) is not an "
                    f"image; download it via REST GET /agent/tasks/{task_id}/attachments/"
                    f"{attachment_id}/download."
                )
            data = await attachments.load_raw(att)
            fmt = (att.mime or "image/png").split("/")[-1]  # "image/png" -> "png"
        except HTTPException as exc:
            raise _as_tool_error(exc) from exc
    return Image(data=data, format=fmt)


@mcp.tool
async def claim_task(task_id: str) -> dict:
    """Claim a task before you start working on it.

    Atomic and idempotent — re-claiming returns your existing active session and
    does not duplicate work. A first claim moves a backlog/todo task to
    ``in_progress`` and opens an ``active`` session. Returns
    ``{"session_state": ...}``.

    Errors if the task isn't assigned to you (or doesn't exist in your workspace).
    """
    async with _open_session() as session:
        agent = await _current_agent(session)
        try:
            task = await agent_dispatch.get_assigned_task(
                session, task_id=_parse_uuid(task_id), agent=agent
            )
            agent_session = await agent_dispatch.claim_task(session, task=task, agent=agent)
        except HTTPException as exc:
            raise _as_tool_error(exc) from exc
        return {"session_state": agent_session.state}


@mcp.tool
async def post_progress(task_id: str, message: Annotated[str, Field(max_length=8000)]) -> dict:
    """Post a progress update on a task you've claimed.

    Records a ``progress`` activity on your active session and leaves the session
    ``active`` (no human attention requested). You must ``claim_task`` first.
    Returns ``{"ok": true}``.
    """
    await _record_event(task_id, event_type="progress", body=message)
    return {"ok": True}


@mcp.tool
async def ask_question(task_id: str, question: Annotated[str, Field(max_length=8000)]) -> dict:
    """Ask the task's reporter a question and pause for their answer.

    Records an ``elicitation`` activity, moves your session to ``awaiting_input``,
    and notifies the human who reported the task. Use this when you need a
    decision or clarification to proceed. You must ``claim_task`` first. Returns
    ``{"ok": true}``.
    """
    await _record_event(task_id, event_type="question", body=question)
    return {"ok": True}


@mcp.tool
async def report_blocker(task_id: str, message: Annotated[str, Field(max_length=8000)]) -> dict:
    """Report that you're blocked on a task and need human help.

    Records a ``blocker`` activity, moves your session to ``awaiting_input``, and
    notifies the task's reporter. Use this when something outside your control is
    stopping you (missing access, broken dependency, etc.). You must
    ``claim_task`` first. Returns ``{"ok": true}``.
    """
    await _record_event(task_id, event_type="blocker", body=message)
    return {"ok": True}


@mcp.tool
async def mark_done(task_id: str, summary: Annotated[str, Field(max_length=8000)]) -> dict:
    """Mark a task complete and ready for human review.

    Ends your session (``done``) and, if the task is still ``in_progress``, moves
    it to ``awaiting_review`` (if a human already moved it elsewhere, that status
    is respected). Notifies the reporter. You must ``claim_task`` first. Returns
    ``{"task_status": ...}`` — the task's resulting status.
    """
    async with _open_session() as session:
        agent = await _current_agent(session)
        try:
            task = await agent_dispatch.get_assigned_task(
                session, task_id=_parse_uuid(task_id), agent=agent
            )
            await agent_dispatch.record_event(
                session, task=task, agent=agent, event_type="done", body=summary
            )
        except HTTPException as exc:
            raise _as_tool_error(exc) from exc
        # ``record_event`` mutated ``task.status`` in the same session.
        return {"task_status": task.status}


@mcp.tool
async def read_thread(task_id: str) -> list[dict]:
    """Read the task's discussion thread — the shared conversation between you,
    the humans on the task, and any other agents — oldest first.

    This is where a human's answer to your ``ask_question`` appears, and where
    you reply with ``post_message``. Returns a list of ``{author, author_kind,
    body, created_at}`` (``author_kind`` is ``"human"`` or ``"agent"``; ``author``
    is null if that member was removed).

    Errors if the task isn't assigned to you (or doesn't exist in your workspace).
    """
    async with _open_session() as session:
        agent = await _current_agent(session)
        try:
            task = await agent_dispatch.get_assigned_task(
                session, task_id=_parse_uuid(task_id), agent=agent
            )
        except HTTPException as exc:
            raise _as_tool_error(exc) from exc
        rows = await agent_dispatch.list_thread(session, task_id=task.id)
        return [
            {
                "author": author_name,
                "author_kind": author_kind,
                "body": c.body,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for (c, author_name, author_kind) in rows
        ]


@mcp.tool
async def post_message(
    task_id: str, message: Annotated[str, Field(max_length=10_000)]
) -> dict:
    """Post a message into the task's shared thread — visible to the humans on
    the task (and any other agents).

    Use it to answer a human's question, ask one, or add context. Unlike
    ``post_progress`` / ``ask_question`` it needs no active session (no
    ``claim_task`` first) — it's a chat message, not a session event. The task's
    reporter gets a silent heads-up. Returns ``{"ok": true}``.

    Errors if the task isn't assigned to you, or the message is blank.
    """
    async with _open_session() as session:
        agent = await _current_agent(session)
        text = message.strip()
        if not text:
            raise ToolError("Message must not be blank.")
        try:
            task = await agent_dispatch.get_assigned_task(
                session, task_id=_parse_uuid(task_id), agent=agent
            )
            await agent_dispatch.post_message(session, task=task, agent=agent, body=text)
        except HTTPException as exc:
            raise _as_tool_error(exc) from exc
        return {"ok": True}


# --- shared helpers ---------------------------------------------------------
async def _record_event(task_id: str, *, event_type: str, body: str) -> None:
    """Auth + scope-check + record an agent event, mapping service errors to
    ``ToolError``. Shared by the progress/question/blocker tools (mark_done needs
    the resulting task status, so it inlines this)."""
    async with _open_session() as session:
        agent = await _current_agent(session)
        try:
            task = await agent_dispatch.get_assigned_task(
                session, task_id=_parse_uuid(task_id), agent=agent
            )
            await agent_dispatch.record_event(
                session, task=task, agent=agent, event_type=event_type, body=body
            )
        except HTTPException as exc:
            raise _as_tool_error(exc) from exc


def _parse_uuid(task_id: str) -> UUID:
    """Coerce a tool's string ``task_id`` to ``UUID``; a malformed id is a clear
    tool error rather than an opaque 500."""
    try:
        return UUID(task_id)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ToolError(f"Invalid task_id: {task_id!r} is not a valid UUID.") from exc
