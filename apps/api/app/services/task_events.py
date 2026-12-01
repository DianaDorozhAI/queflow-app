"""Task activity-journal recording.

Two entry points:

* :func:`record_event` — append a single :class:`~app.models.task_event.TaskEvent`
  (used for whole-task events: ``created`` / ``deleted``, and reused by the diff
  helper for each computed change).
* :func:`record_task_changes` — diff a task's ``before`` snapshot against its now
  patched state and emit the right event(s) for the keys the client actually sent
  (``body.model_fields_set``), so an untouched field never produces noise.

Callers are responsible for the unit of work (this only ``add``\\s rows and
flushes); the request's session handles commit/rollback.

Values are stored as opaque strings so one table covers every field — ``None``
stays ``None`` (a genuine "cleared"), everything else is ``str()``-ified.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Member, Task, TaskEvent
from app.schemas.task_event import TaskEventOut

# Plain scalar fields whose change is journaled generically as "field_changed".
# (status / assignee_id get their own, more specific handling below.)
_SIMPLE_FIELDS = (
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


def _stringify(value: Any) -> str | None:
    """Render a value for storage: ``None`` stays ``None``; everything else
    becomes ``str`` (UUIDs, dates, ints all have faithful ``str`` forms)."""
    return None if value is None else str(value)


async def record_event(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    task_id: UUID,
    actor_id: UUID | None,
    kind: str,
    field: str | None = None,
    old: Any = None,
    new: Any = None,
) -> TaskEvent:
    """Insert one journal row. Stringifies ``old`` / ``new`` (``None`` preserved)."""
    event = TaskEvent(
        workspace_id=workspace_id,
        task_id=task_id,
        actor_id=actor_id,
        kind=kind,
        field=field,
        old_value=_stringify(old),
        new_value=_stringify(new),
    )
    session.add(event)
    await session.flush()
    return event


async def record_task_changes(
    session: AsyncSession,
    *,
    task: Task,
    before: dict[str, Any],
    body: Any,
    actor_id: UUID | None,
    completed_status_ids: set[str],
) -> list[TaskEvent]:
    """Diff ``before`` against the already-patched ``task`` for the keys the
    client sent (``body.model_fields_set``) and emit a journal event per real
    change. Returns the events written (possibly empty).

    Event mapping:
      * ``status`` — if changed: ``completed`` when the new status is in
        ``completed_status_ids``; ``reopened`` when moving *out* of a completed
        status; otherwise ``status_changed``. One event, ``field="status"``.
      * ``assignee_id`` — changed to non-null → ``assigned``; to null →
        ``unassigned`` (``field="assignee_id"``).
      * title / priority / area_id / start_date / due_date / sprint_id /
        estimate_hours / company_id / description →
        ``field_changed`` with the field name + old/new.
    """
    fields_set = body.model_fields_set
    events: list[TaskEvent] = []

    async def _emit(kind: str, field: str | None, old: Any, new: Any) -> None:
        events.append(
            await record_event(
                session,
                workspace_id=task.workspace_id,
                task_id=task.id,
                actor_id=actor_id,
                kind=kind,
                field=field,
                old=old,
                new=new,
            )
        )

    # --- status: pick the single most specific kind --------------------------
    if "status" in fields_set:
        old_status = before.get("status")
        new_status = task.status
        if old_status != new_status:
            old_completed = old_status in completed_status_ids
            new_completed = new_status in completed_status_ids
            if new_completed:
                kind = "completed"
            elif old_completed and not new_completed:
                kind = "reopened"
            else:
                kind = "status_changed"
            await _emit(kind, "status", old_status, new_status)

    # --- assignee: assigned vs unassigned ------------------------------------
    if "assignee_id" in fields_set:
        old_assignee = before.get("assignee_id")
        new_assignee = task.assignee_id
        if old_assignee != new_assignee:
            kind = "unassigned" if new_assignee is None else "assigned"
            await _emit(kind, "assignee_id", old_assignee, new_assignee)

    # --- generic scalar fields ------------------------------------------------
    for field in _SIMPLE_FIELDS:
        if field not in fields_set:
            continue
        old_value = before.get(field)
        new_value = getattr(task, field)
        if old_value != new_value:
            await _emit("field_changed", field, old_value, new_value)

    return events


def _to_out(event: TaskEvent, task_title: str, actor_name: str | None, actor_kind: str | None):
    return TaskEventOut(
        id=event.id,
        task_id=event.task_id,
        task_title=task_title,
        actor_id=event.actor_id,
        actor_name=actor_name,
        actor_kind=actor_kind,
        kind=event.kind,
        field=event.field,
        old_value=event.old_value,
        new_value=event.new_value,
        created_at=event.created_at,
    )


async def list_events(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    task_id: UUID | None = None,
    kind: str | None = None,
    actor_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[TaskEventOut]:
    """Workspace-scoped journal feed, newest-first, with the denormalized
    ``task_title`` / ``actor_name`` / ``actor_kind`` resolved in a single JOIN
    (no N+1). The Member join is an outer join so an event whose actor was
    deleted (``actor_id`` NULL, or the row gone) still lists, with null actor.

    Optional filters: ``task_id`` (per-task history), ``kind``, ``actor_id``.
    ``limit`` / ``offset`` paginate.
    """
    actor = aliased(Member)
    stmt = (
        select(
            TaskEvent,
            Task.title,
            actor.display_name,
            actor.kind,
        )
        .join(Task, Task.id == TaskEvent.task_id)
        .outerjoin(actor, actor.id == TaskEvent.actor_id)
        .where(TaskEvent.workspace_id == workspace_id)
    )
    if task_id is not None:
        stmt = stmt.where(TaskEvent.task_id == task_id)
    if kind is not None:
        stmt = stmt.where(TaskEvent.kind == kind)
    if actor_id is not None:
        stmt = stmt.where(TaskEvent.actor_id == actor_id)
    # Newest-first. Tie-break on id so rows sharing a created_at (same flush)
    # have a stable, deterministic order.
    stmt = stmt.order_by(TaskEvent.created_at.desc(), TaskEvent.id.desc())
    stmt = stmt.limit(limit).offset(offset)

    rows = (await session.execute(stmt)).all()
    return [
        _to_out(event, task_title, actor_name, actor_kind)
        for (event, task_title, actor_name, actor_kind) in rows
    ]
