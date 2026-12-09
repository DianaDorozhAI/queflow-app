"""Task endpoints: list (filtered), create (product-aware), detail, patch, soft-delete."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.models import AgentActivity, AgentSession, Comment, Member, Task
from app.schemas.agent import AgentSessionOut, TaskActivityOut
from app.schemas.attachment import AttachmentOut
from app.schemas.task import CommentCreate, CommentOut, TaskCreate, TaskOut, TaskPatch
from app.schemas.task_event import TaskEventOut
from app.services import attachments as attachments_svc
from app.services import ai_workflows
from app.services import task_events as task_events_svc
from app.services.auth import get_current_member
from app.services.comments import notify_mentions
from app.services.config_loader import get_workspace_statuses
from app.services.crm import assert_company_in_workspace
from app.services.sprints import assert_sprint_for_task
from app.services.tasks import (
    VALID_PRIORITIES,
    assert_area_in_product,
    assert_deal_in_workspace,
    assert_member_in_workspace,
    derive_description,
    get_product_for_workspace,
    get_task_type,
    notify_assignment,
    notify_description_mentions,
    notify_status_transition,
    serialize_task,
    validate_create,
    validate_status,
)

# Fields snapshotted before a patch so the journal can diff old vs new. Matches
# the keys ``task_events.record_task_changes`` looks at.
_JOURNALED_FIELDS = (
    "status",
    "assignee_id",
    "title",
    "priority",
    "area_id",
    "start_date",
    "due_date",
    "sprint_id",
    "estimate_hours",
    "company_id",
    "description",
)


def _completed_status_ids() -> set[str]:
    """Status ids whose category is "completed" for the deployment's product
    config. A move *into* one of these is a "completed" event; a move *out* is
    "reopened". Statuses are not persisted per-product in this increment (see
    ``config_loader.get_workspace_statuses``)."""
    return {s["id"] for s in get_workspace_statuses() if s.get("category") == "completed"}

router = APIRouter(prefix="/tasks", tags=["tasks"])


async def _get_owned_task(
    session: AsyncSession, task_id: UUID, workspace_id: UUID, *, lock: bool = False,
) -> Task:
    """Fetch a non-deleted task scoped to the workspace, or 404."""
    stmt = select(Task).where(
        Task.id == task_id, Task.workspace_id == workspace_id, Task.is_deleted.is_(False),
    )
    task = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


@router.get("", response_model=list[TaskOut])
async def list_tasks(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    product_id: Annotated[UUID | None, Query()] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    assignee_id: Annotated[UUID | None, Query()] = None,
    deal_id: Annotated[UUID | None, Query()] = None,
    parent_id: Annotated[UUID | None, Query()] = None,
    company_id: Annotated[UUID | None, Query()] = None,
    sprint_id: Annotated[UUID | None, Query()] = None,
    # "true" lists the backlog — tasks planned into no sprint at all. A plain
    # sprint_id filter cannot express that (absent means "no filter").
    no_sprint: Annotated[bool, Query()] = False,
) -> list[TaskOut]:
    stmt = select(Task).where(Task.workspace_id == current.workspace_id, Task.is_deleted.is_(False))
    if product_id is not None:
        stmt = stmt.where(Task.product_id == product_id)
    if status_filter is not None:
        stmt = stmt.where(Task.status == status_filter)
    if assignee_id is not None:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    if deal_id is not None:
        stmt = stmt.where(Task.deal_id == deal_id)
    if parent_id is not None:
        stmt = stmt.where(Task.parent_id == parent_id)
    if company_id is not None:
        stmt = stmt.where(Task.company_id == company_id)
    if sprint_id is not None:
        stmt = stmt.where(Task.sprint_id == sprint_id)
    elif no_sprint:
        stmt = stmt.where(Task.sprint_id.is_(None))
    # Ordered by status, then board_order (board column ordering).
    stmt = stmt.order_by(Task.status, Task.board_order, Task.created_at)

    tasks = (await session.execute(stmt)).scalars().all()
    return [await serialize_task(session, t) for t in tasks]


async def _assert_parent_process(
    session: AsyncSession, parent_id: UUID, workspace_id: UUID, product_id: UUID
) -> None:
    """A task may only be nested under a process in the same product."""
    parent = (
        await session.execute(
            select(Task).where(
                Task.id == parent_id,
                Task.workspace_id == workspace_id,
                Task.product_id == product_id,
                Task.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if parent is None:
        raise HTTPException(status_code=422, detail="Parent process not found in this workspace")
    if parent.type_key != "process":
        raise HTTPException(status_code=422, detail="A task can only belong to a process")


async def _assert_no_parent_cycle(
    session: AsyncSession, *, task_id: UUID, proposed_parent_id: UUID, workspace_id: UUID
) -> None:
    """Reject a ``parent_id`` that would form a cycle — the proposed parent being
    ``task_id`` itself or one of its descendants. Walks up the parent chain from
    the proposed parent; reaching ``task_id`` means the new link closes a loop.
    Bounded by a ``seen`` set so a pre-existing corrupt cycle can't spin forever.
    """
    current_id: UUID | None = proposed_parent_id
    seen: set[UUID] = set()
    while current_id is not None:
        if current_id == task_id:
            raise HTTPException(
                status_code=422,
                detail="Parent would create a cycle (it is a descendant of this task)",
            )
        if current_id in seen:
            break  # a pre-existing cycle upstream — stop rather than loop
        seen.add(current_id)
        current_id = (
            await session.execute(
                select(Task.parent_id).where(
                    Task.id == current_id, Task.workspace_id == workspace_id
                )
            )
        ).scalar_one_or_none()


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    body: TaskCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TaskOut:
    product = await get_product_for_workspace(session, body.product_id, current.workspace_id)
    task_type = await get_task_type(session, product.id, body.type_key)

    await validate_create(
        session,
        product=product,
        task_type=task_type,
        area_id=body.area_id,
        assignee_id=body.assignee_id,
        priority=body.priority,
        custom_fields=body.custom_fields,
        workspace_id=current.workspace_id,
    )
    if body.deal_id is not None:
        await assert_deal_in_workspace(session, body.deal_id, current.workspace_id)
    if body.parent_id is not None:
        await _assert_parent_process(session, body.parent_id, current.workspace_id, product.id)
    if body.company_id is not None:
        await assert_company_in_workspace(session, body.company_id, current.workspace_id)
    if body.sprint_id is not None:
        await assert_sprint_for_task(
            session,
            body.sprint_id,
            workspace_id=current.workspace_id,
            product_id=product.id,
        )

    # Initial status: honor an explicit choice (validated against the product's
    # workflow), else default to "backlog".
    if body.status is not None:
        validate_status(body.status)
    initial_status = body.status or "backlog"

    # Task types keep their prose in a per-type custom field, not the task's
    # description column. Mirror that first long-text field onto the description
    # so it shows on the task's face without a manual copy-paste (unless the
    # caller sent an explicit description — e.g. a process's own field).
    description = body.description
    if not (description and description.strip()):
        description = derive_description(task_type, body.custom_fields)

    task = Task(
        workspace_id=current.workspace_id,
        product_id=product.id,
        type_key=body.type_key,
        title=body.title,
        description=description,
        status=initial_status,
        priority=body.priority,
        area_id=body.area_id,
        assignee_id=body.assignee_id,
        reporter_id=current.id,
        deal_id=body.deal_id,
        company_id=body.company_id,
        parent_id=body.parent_id,
        sprint_id=body.sprint_id,
        start_date=body.start_date,
        due_date=body.due_date,
        estimate_hours=body.estimate_hours,
        board_order=0,
        custom_fields=body.custom_fields,
        is_deleted=False,
    )
    session.add(task)
    await session.flush()
    await session.refresh(task)
    await task_events_svc.record_event(
        session,
        workspace_id=task.workspace_id,
        task_id=task.id,
        actor_id=current.id,
        kind="created",
    )
    # Ping the assignee if the task is created already assigned to someone else.
    await notify_assignment(session, task=task, actor=current, new_assignee_id=task.assignee_id)
    return await serialize_task(session, task)


@router.get("/{task_id}", response_model=TaskOut)
async def get_task(
    task_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TaskOut:
    task = await _get_owned_task(session, task_id, current.workspace_id)
    return await serialize_task(session, task)


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: UUID,
    body: TaskPatch,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TaskOut:
    task = await _get_owned_task(session, task_id, current.workspace_id, lock=True)
    product = await get_product_for_workspace(session, task.product_id, current.workspace_id)

    # Snapshot the journaled fields BEFORE applying the patch, so the activity
    # journal can diff old vs new (see task_events.record_task_changes below).
    before = {field: getattr(task, field) for field in _JOURNALED_FIELDS}

    # Only apply keys the client actually sent (so null clears, absent leaves).
    fields_set = body.model_fields_set

    if "status" in fields_set and body.status is not None:
        validate_status(body.status)
    if (("status" in fields_set and body.status != task.status)
            or ("assignee_id" in fields_set and body.assignee_id != task.assignee_id)):
        latest = await ai_workflows.latest_attempt(session, task_id)
        if latest and latest.state in (*ai_workflows.ACTIVE_STATES, "failed"):
            raise HTTPException(409, "Use the task's AI workflow controls to change its assignment or status")
    if (
        "priority" in fields_set
        and body.priority is not None
        and body.priority not in VALID_PRIORITIES
    ):
        raise HTTPException(status_code=422, detail=f"Invalid priority '{body.priority}'")
    if "area_id" in fields_set and body.area_id is not None:
        # Reuse the create-time check that the area belongs to the product.
        await assert_area_in_product(session, body.area_id, product.id)
    if "assignee_id" in fields_set and body.assignee_id is not None:
        await assert_member_in_workspace(session, body.assignee_id, current.workspace_id)
    if "deal_id" in fields_set and body.deal_id is not None:
        await assert_deal_in_workspace(session, body.deal_id, current.workspace_id)
    if "company_id" in fields_set and body.company_id is not None:
        await assert_company_in_workspace(session, body.company_id, current.workspace_id)
    if "sprint_id" in fields_set and body.sprint_id is not None:
        await assert_sprint_for_task(
            session,
            body.sprint_id,
            workspace_id=current.workspace_id,
            product_id=task.product_id,
        )
    # Validate the resulting window, not just the half that was sent: dragging
    # a bar past its own end (or the end before the start) must be refused
    # before it is written, or the Gantt would render a negative-length bar.
    new_start = body.start_date if "start_date" in fields_set else task.start_date
    new_due = body.due_date if "due_date" in fields_set else task.due_date
    if new_start is not None and new_due is not None and new_due < new_start:
        raise HTTPException(status_code=422, detail="Due date is before the start date")
    if "parent_id" in fields_set and body.parent_id is not None:
        if body.parent_id == task.id:
            raise HTTPException(status_code=422, detail="A task cannot be its own process")
        await _assert_parent_process(session, body.parent_id, current.workspace_id, product.id)
        await _assert_no_parent_cycle(
            session,
            task_id=task.id,
            proposed_parent_id=body.parent_id,
            workspace_id=current.workspace_id,
        )

    for key in fields_set:
        if key == "mentioned_member_ids":
            continue  # transient notify-only field, not a Task column
        setattr(task, key, getattr(body, key))

    await session.flush()
    await session.refresh(task)
    # Journal every change (status/completion/reopen, (un)assignment, field
    # edits) against the human who made it.
    await task_events_svc.record_task_changes(
        session,
        task=task,
        before=before,
        body=body,
        actor_id=current.id,
        completed_status_ids=_completed_status_ids(),
    )

    # Best-effort Telegram ping when the task entered "in progress" / "done".
    # Never raises (guarded end-to-end), so it can't break the status update.
    if "status" in fields_set and body.status is not None:
        await notify_status_transition(
            session,
            task=task,
            actor=current,
            old_status=before["status"],
            new_status=task.status,
        )

    # Ping the new assignee when the task is (re)assigned to someone else.
    if "assignee_id" in fields_set and task.assignee_id != before["assignee_id"]:
        await notify_assignment(
            session, task=task, actor=current, new_assignee_id=task.assignee_id
        )

    # Ping members newly @-tagged in the description (dedup vs the old text).
    if body.mentioned_member_ids:
        await notify_description_mentions(
            session,
            task=task,
            actor=current,
            mentioned_member_ids=body.mentioned_member_ids,
            new_description=task.description,
            old_description=before["description"],
        )

    return await serialize_task(session, task)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    task = await _get_owned_task(session, task_id, current.workspace_id)
    task.is_deleted = True
    await task_events_svc.record_event(
        session,
        workspace_id=task.workspace_id,
        task_id=task.id,
        actor_id=current.id,
        kind="deleted",
    )
    await session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{task_id}/events", response_model=list[TaskEventOut])
async def list_task_events(
    task_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TaskEventOut]:
    """Activity journal for one task (newest-first). 404 if the task isn't the
    caller's (also covers cross-workspace — don't leak existence)."""
    await _get_owned_task(session, task_id, current.workspace_id)
    return await task_events_svc.list_events(
        session,
        workspace_id=current.workspace_id,
        task_id=task_id,
        limit=limit,
        offset=offset,
    )


@router.get("/{task_id}/activity", response_model=TaskActivityOut)
async def get_task_activity(
    task_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TaskActivityOut:
    """Human-readable view of an agent's work on a task: the latest session
    state + its activity timeline. Workspace-scoped (404 if the task isn't the
    caller's). The agent-auth ``GET /agent/tasks/{id}`` is the agent's own view;
    this powers the board's activity timeline. ``session`` is null until an
    agent claims the task."""
    # 404 here also covers cross-workspace access (don't leak existence).
    await _get_owned_task(session, task_id, current.workspace_id)

    # Latest session on the task (one assignee per task, but read any agent's
    # run — the human isn't tied to a specific agent identity).
    agent_session = (
        await session.execute(
            select(AgentSession)
            .where(AgentSession.task_id == task_id)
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

    return TaskActivityOut(
        session=AgentSessionOut.model_validate(agent_session) if agent_session else None,
        activities=activities,  # validated by AgentActivityOut (from_attributes)
    )


# --- Comments (human, JWT) ---------------------------------------------------
async def _serialize_comment(session: AsyncSession, comment: Comment) -> CommentOut:
    """Wire shape for a comment, with its uploaded attachments embedded."""
    atts = await attachments_svc.list_for_comment(session, comment.id)
    return CommentOut(
        id=comment.id,
        task_id=comment.task_id,
        author_id=comment.author_id,
        body=comment.body,
        attachments=[AttachmentOut.model_validate(a) for a in atts],
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


async def _get_owned_comment(
    session: AsyncSession, task_id: UUID, comment_id: UUID, workspace_id: UUID
) -> Comment:
    """Fetch a comment on a workspace-owned, non-deleted task, or 404 (also
    covers a foreign task/comment — don't leak existence)."""
    await _get_owned_task(session, task_id, workspace_id)
    comment = (
        await session.execute(
            select(Comment).where(Comment.id == comment_id, Comment.task_id == task_id)
        )
    ).scalar_one_or_none()
    if comment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found")
    return comment


@router.get("/{task_id}/comments", response_model=list[CommentOut])
async def list_task_comments(
    task_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[CommentOut]:
    """The task's discussion thread, oldest first. Workspace-scoped via the
    task lookup (404 for foreign/deleted tasks, so existence isn't leaked)."""
    await _get_owned_task(session, task_id, current.workspace_id)
    rows = (
        (
            await session.execute(
                select(Comment)
                .where(Comment.task_id == task_id)
                .order_by(Comment.created_at, Comment.id)
            )
        )
        .scalars()
        .all()
    )
    return [await _serialize_comment(session, c) for c in rows]


@router.post(
    "/{task_id}/comments",
    response_model=CommentOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_task_comment(
    task_id: UUID,
    body: CommentCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CommentOut:
    """Add a comment authored by the caller — discussion stays out of the
    task description. Any @-tagged members are pinged (best-effort)."""
    task = await _get_owned_task(session, task_id, current.workspace_id)
    comment = Comment(task_id=task.id, author_id=current.id, body=body.body)
    session.add(comment)
    await session.flush()
    await session.refresh(comment)
    # Ping @-tagged members (best-effort; a delivery failure never breaks the
    # comment, and non-workspace ids are ignored inside notify_mentions).
    await notify_mentions(
        session,
        task=task,
        author=current,
        mentioned_member_ids=body.mentioned_member_ids,
        body=comment.body,
    )
    return await _serialize_comment(session, comment)


@router.delete("/{task_id}/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task_comment(
    task_id: UUID,
    comment_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Only the comment's author may delete it (hard delete)."""
    await _get_owned_task(session, task_id, current.workspace_id)
    comment = (
        await session.execute(
            select(Comment).where(Comment.id == comment_id, Comment.task_id == task_id)
        )
    ).scalar_one_or_none()
    if comment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found")
    if comment.author_id != current.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the comment author can delete it",
        )
    await session.delete(comment)
    await session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{task_id}/comments/{comment_id}/attachments",
    response_model=AttachmentOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_comment_attachment(
    task_id: UUID,
    comment_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    file: Annotated[UploadFile, File()],
) -> AttachmentOut:
    """Attach a file to a comment (same type allow-list + size cap as task
    uploads). Workspace-scoped via the task/comment lookup (404 otherwise)."""
    comment = await _get_owned_comment(session, task_id, comment_id, current.workspace_id)
    data = await _read_upload(file)
    att = await attachments_svc.create_for_comment(
        session,
        comment=comment,
        workspace_id=current.workspace_id,
        uploader_id=current.id,
        filename=file.filename,
        declared_mime=file.content_type,
        data=data,
    )
    return AttachmentOut.model_validate(att)


@router.get("/{task_id}/comments/{comment_id}/attachments/{attachment_id}/download")
async def download_comment_attachment(
    task_id: UUID,
    comment_id: UUID,
    attachment_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Stream a comment attachment's bytes (inline). Workspace-scoped (404 else)."""
    await _get_owned_comment(session, task_id, comment_id, current.workspace_id)
    att = await attachments_svc.get_for_comment(session, comment_id, attachment_id)
    return await attachments_svc.download_response(att)


# --- Attachments (human, JWT) ----------------------------------------------
async def _read_upload(file: UploadFile) -> bytes:
    """Read an upload fully into memory, aborting at the size cap so a huge
    upload can't exhaust memory before the service-layer length check."""
    cap = attachments_svc.max_bytes()
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(256 * 1024):
        total += len(chunk)
        if total > cap:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File too large (max {settings.max_attachment_mb} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "/{task_id}/attachments",
    response_model=AttachmentOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    task_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    file: Annotated[UploadFile, File()],
) -> AttachmentOut:
    """Attach a file to a task. Images become agent-readable via vision over MCP;
    text/pdf are stored for download. Validated against the type allow-list and
    the per-file size cap (``QUEFLOW_MAX_ATTACHMENT_MB``)."""
    task = await _get_owned_task(session, task_id, current.workspace_id)
    data = await _read_upload(file)
    att = await attachments_svc.create_for_task(
        session,
        task=task,
        uploader_id=current.id,
        filename=file.filename,
        declared_mime=file.content_type,
        data=data,
    )
    return AttachmentOut.model_validate(att)


@router.get("/{task_id}/attachments", response_model=list[AttachmentOut])
async def list_task_attachments(
    task_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[AttachmentOut]:
    """List a task's attachments (metadata only; fetch bytes via ``/download``)."""
    await _get_owned_task(session, task_id, current.workspace_id)
    rows = await attachments_svc.list_for_task(session, task_id)
    return [AttachmentOut.model_validate(a) for a in rows]


@router.get("/{task_id}/attachments/{attachment_id}/download")
async def download_task_attachment(
    task_id: UUID,
    attachment_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Stream an attachment's bytes (inline). Workspace-scoped (404 otherwise)."""
    await _get_owned_task(session, task_id, current.workspace_id)
    att = await attachments_svc.get_for_task(session, task_id, attachment_id)
    return await attachments_svc.download_response(att)
