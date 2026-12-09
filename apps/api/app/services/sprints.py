"""Sprint rules: ownership, the single-active invariant, stats and burndown.

Kept out of the router so the same logic serves REST and (later) MCP. Two
deliberate choices worth knowing before changing anything here:

* **One active sprint per product.** Activating a second one is refused with a
  409 naming the current sprint. "Active" is what the board defaults to and what
  the burndown is drawn for; two of them would make both readings ambiguous.
* **Burndown is derived from the activity journal**, not from a nightly
  snapshot table. ``task_event`` already records ``completed`` / ``reopened``
  against a timestamp, so the curve is reconstructable for any past window.
  The trade-offs are stated in ``burndown`` below.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, Sprint, Task, TaskEvent
from app.models.sprint import SPRINT_STATES
from app.schemas.sprint import BurndownPoint, SprintBurndown, SprintStats
from app.services.config_loader import get_workspace_statuses

ZERO = Decimal("0.00")


def completed_status_ids() -> set[str]:
    """Status ids the product's workflow marks as completed."""
    return {s["id"] for s in get_workspace_statuses() if s.get("category") == "completed"}


def validate_state(state: str) -> None:
    if state not in SPRINT_STATES:
        allowed = ", ".join(SPRINT_STATES)
        raise HTTPException(
            status_code=422,
            detail=f"Invalid sprint state {state!r} (expected one of {allowed})",
        )


async def get_owned_sprint(session: AsyncSession, sprint_id: UUID, workspace_id: UUID) -> Sprint:
    """A sprint in the caller's workspace, or 404 (a foreign sprint is
    indistinguishable from a missing one — no cross-workspace existence leak)."""
    sprint = (
        await session.execute(
            select(Sprint).where(Sprint.id == sprint_id, Sprint.workspace_id == workspace_id)
        )
    ).scalar_one_or_none()
    if sprint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sprint not found")
    return sprint


async def assert_sprint_for_task(
    session: AsyncSession, sprint_id: UUID, *, workspace_id: UUID, product_id: UUID
) -> Sprint:
    """A task's ``sprint_id`` must point at a sprint of the same workspace AND
    the same product — planning a task into another product's sprint would put
    it on a roadmap it does not belong to."""
    sprint = await get_owned_sprint(session, sprint_id, workspace_id)
    if sprint.product_id != product_id:
        raise HTTPException(status_code=422, detail="Sprint belongs to a different product")
    return sprint


async def assert_product_in_workspace(
    session: AsyncSession, product_id: UUID, workspace_id: UUID
) -> Product:
    product = (
        await session.execute(
            select(Product).where(Product.id == product_id, Product.workspace_id == workspace_id)
        )
    ).scalar_one_or_none()
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product


async def assert_single_active(
    session: AsyncSession, *, product_id: UUID, exclude_id: UUID | None = None
) -> None:
    """Refuse a second active sprint on the same product (409, naming the one
    already running) rather than leaving "the active sprint" ambiguous."""
    await session.execute(select(Product.id).where(Product.id == product_id).with_for_update())
    stmt = select(Sprint).where(Sprint.product_id == product_id, Sprint.state == "active")
    if exclude_id is not None:
        stmt = stmt.where(Sprint.id != exclude_id)
    current = (await session.execute(stmt)).scalars().first()
    if current is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Sprint {current.name!r} is already active. "
                "Close it first, or set this one to planned."
            ),
        )


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------


async def sprint_tasks(session: AsyncSession, sprint_id: UUID) -> list[Task]:
    """Live (non-deleted) tasks planned into the sprint."""
    return list(
        (
            await session.execute(
                select(Task).where(Task.sprint_id == sprint_id, Task.is_deleted.is_(False))
            )
        )
        .scalars()
        .all()
    )


def stats_from(tasks: list[Task], done_ids: set[str]) -> SprintStats:
    estimated = ZERO
    done_hours = ZERO
    done = 0
    unestimated = 0
    for task in tasks:
        hours = task.estimate_hours
        if hours is None:
            unestimated += 1
        else:
            estimated += hours
        if task.status in done_ids:
            done += 1
            if hours is not None:
                done_hours += hours
    return SprintStats(
        tasks=len(tasks),
        done=done,
        estimated_hours=estimated,
        done_hours=done_hours,
        unestimated=unestimated,
    )


async def compute_stats(session: AsyncSession, sprint_id: UUID) -> SprintStats:
    return stats_from(await sprint_tasks(session, sprint_id), completed_status_ids())


# ---------------------------------------------------------------------------
# Burndown
# ---------------------------------------------------------------------------


async def _completion_days(session: AsyncSession, task_ids: list[UUID]) -> dict[UUID, date]:
    """For each task, the day of its most recent ``completed`` journal event.

    Only consulted for tasks currently in a completed status, so a task that was
    completed and later reopened does not count as burnt down.
    """
    if not task_ids:
        return {}
    rows = (
        await session.execute(
            select(TaskEvent.task_id, func.max(TaskEvent.created_at))
            .where(TaskEvent.task_id.in_(task_ids), TaskEvent.kind == "completed")
            .group_by(TaskEvent.task_id)
        )
    ).all()
    out: dict[UUID, date] = {}
    for task_id, completed_at in rows:
        if completed_at is not None:
            out[task_id] = completed_at.date()
    return out


async def burndown(session: AsyncSession, sprint: Sprint) -> SprintBurndown:
    """The sprint's remaining-hours curve, one point per day of the window.

    Honest about three things, because each would otherwise be invisible:

    * **Unestimated tasks are excluded** from the curve and reported as a count.
      Folding them in as 0 h would make a half-estimated sprint look nearly
      finished.
    * **Scope is the sprint's current membership.** A task added mid-sprint is
      part of the curve from day one; the journal records status changes, not
      when a task joined a sprint, so a scope-change line would be invented.
    * **The future is not drawn.** Points stop at today (``truncated_at``); the
      ideal line still spans the whole window so the gap stays readable.
    """
    tasks = await sprint_tasks(session, sprint.id)
    done_ids = completed_status_ids()

    total = ZERO
    unestimated = 0
    for task in tasks:
        if task.estimate_hours is None:
            unestimated += 1
        else:
            total += task.estimate_hours

    finished = [t for t in tasks if t.status in done_ids and t.estimate_hours is not None]
    completed_on = await _completion_days(session, [t.id for t in finished])

    # A task completed before the journal existed (or created straight into a
    # done status) has no event — fall back to its last-modified day so its
    # hours still leave the curve instead of hanging open forever.
    burnt_by_day: dict[date, Decimal] = {}
    for task in finished:
        day = completed_on.get(task.id) or task.updated_at.date()
        day = min(max(day, sprint.starts_on), sprint.ends_on)
        burnt_by_day[day] = burnt_by_day.get(day, ZERO) + task.estimate_hours

    span_days = (sprint.ends_on - sprint.starts_on).days + 1
    today = datetime.now(UTC).date()
    last_real = min(sprint.ends_on, today)

    points: list[BurndownPoint] = []
    remaining = total
    for index in range(span_days):
        day = sprint.starts_on + timedelta(days=index)
        remaining -= burnt_by_day.get(day, ZERO)
        if day > last_real:
            break
        ideal = total - (total * Decimal(index + 1) / Decimal(span_days))
        points.append(
            BurndownPoint(
                day=day,
                remaining_hours=remaining,
                ideal_hours=ideal.quantize(Decimal("0.01")),
            )
        )

    return SprintBurndown(
        sprint_id=sprint.id,
        total_hours=total,
        capacity_hours=sprint.capacity_hours,
        unestimated=unestimated,
        points=points,
        truncated_at=last_real if today < sprint.ends_on else None,
    )


async def detach_tasks(session: AsyncSession, sprint_id: UUID) -> int:
    """Clear ``sprint_id`` on every task pointing at this sprint, returning the
    count. Done explicitly rather than left to the FK's ON DELETE SET NULL: the
    behaviour then holds on any dialect (SQLite in tests does not enforce it by
    default), and a task keeping a dangling sprint id would render a sprint the
    UI can no longer resolve.
    """
    result = await session.execute(
        update(Task).where(Task.sprint_id == sprint_id).values(sprint_id=None)
    )
    await session.flush()
    return result.rowcount or 0


# ---------------------------------------------------------------------------
# Close
# ---------------------------------------------------------------------------


async def close_sprint(
    session: AsyncSession,
    *,
    sprint: Sprint,
    move_to_sprint_id: UUID | None,
    workspace_id: UUID,
) -> tuple[int, UUID | None]:
    """Close a sprint and move its unfinished tasks out of it.

    Returns ``(moved_count, target_sprint_id)``. The target must be an open
    sprint of the same product; ``None`` sends the leftovers to the backlog.
    Finished tasks stay attached — that is the sprint's record of what it did.
    """
    target: Sprint | None = None
    if move_to_sprint_id is not None:
        target = await get_owned_sprint(session, move_to_sprint_id, workspace_id)
        if target.id == sprint.id:
            raise HTTPException(status_code=422, detail="Cannot move tasks into the same sprint")
        if target.product_id != sprint.product_id:
            raise HTTPException(status_code=422, detail="Target sprint belongs to another product")
        if target.state == "closed":
            raise HTTPException(status_code=422, detail="Target sprint is already closed")

    done_ids = completed_status_ids()
    moved = 0
    for task in await sprint_tasks(session, sprint.id):
        if task.status in done_ids:
            continue
        task.sprint_id = target.id if target else None
        moved += 1

    sprint.state = "closed"
    sprint.closed_at = datetime.now(UTC)
    await session.flush()
    return moved, target.id if target else None
