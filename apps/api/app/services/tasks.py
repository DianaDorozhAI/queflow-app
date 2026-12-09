"""Task domain logic: product-aware create validation, status validation, and
serialization to the wire shape (including the derived ``area_path``)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Deal, Member, Product, ProductArea, Task, TaskType
from app.schemas.task import TaskOut
from app.services import notifications
from app.services.config_loader import get_workspace_statuses

VALID_PRIORITIES = ("low", "medium", "high")

# A status change is announced to the task reporter's Telegram only when the task
# ENTERS one of these workflow categories — "started" ("in progress") or
# "completed" ("done"). Re-ordering within a category (e.g. in_progress -> review,
# both "started") does not re-notify.
NOTIFY_ON_CATEGORIES = ("started", "completed")

# Fallback id -> category for configs that omit ``category`` (mirrors the default
# workflow in config_loader.DEFAULT_STATUSES) so the feature still works there.
_FALLBACK_CATEGORY = {
    "backlog": "backlog",
    "todo": "unstarted",
    "in_progress": "started",
    "awaiting_review": "started",
    "review": "started",
    "done": "completed",
}


# 422 by numeric literal: Starlette renamed the named constant
# (UNPROCESSABLE_ENTITY -> UNPROCESSABLE_CONTENT) and deprecated the old name,
# but the project's FastAPI floor (>=0.115) only ships the old one. The literal
# is unambiguous and warning-free across both.
_HTTP_422 = 422


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=_HTTP_422, detail=detail)


def _has_value(custom_fields: dict[str, Any], key: str) -> bool:
    """A required value-bearing field counts as present only if it carries a
    non-empty value (``None``, ``""``, ``[]``, ``{}`` are all "missing")."""
    if key not in custom_fields:
        return False
    value = custom_fields[key]
    if value is None:
        return False
    if isinstance(value, (str, list, dict)) and len(value) == 0:
        return False
    return True


async def get_product_for_workspace(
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


async def get_task_type(session: AsyncSession, product_id: UUID, type_key: str) -> TaskType:
    task_type = (
        await session.execute(
            select(TaskType).where(TaskType.product_id == product_id, TaskType.key == type_key)
        )
    ).scalar_one_or_none()
    if task_type is not None:
        return task_type
    if type_key == "process":
        return TaskType(
            product_id=product_id, key="process", name="Process",
            default_assignee_kind="any", create_fields=[], detail_fields=[],
        )
    raise _unprocessable(f"Unknown task type '{type_key}' for this product")


def _valid_status_ids() -> set[str]:
    # Statuses are not persisted per-product in this increment; they come from
    # the deployment's product config (see config_loader.get_workspace_statuses).
    return {s["id"] for s in get_workspace_statuses()}


def task_creation_fields(task_type: TaskType) -> list[dict[str, Any]]:
    fields = task_type.create_fields or []
    if (task_type.key, task_type.name) != ("new_section", "New section"):
        return fields
    # Existing workspaces have a copy of the bundled template from signup.
    # A task title is enough to start a proposal in the bundled template.
    optional = {("section_name", "Proposed name"), ("rationale", "Why we need it")}
    return [
        {**field, "required": False}
        if (field.get("key"), field.get("label")) in optional
        else field
        for field in fields
    ]


async def validate_create(
    session: AsyncSession,
    *,
    product: Product,
    task_type: TaskType,
    area_id: UUID | None,
    assignee_id: UUID | None,
    priority: str,
    custom_fields: dict[str, Any],
    workspace_id: UUID,
) -> None:
    """Enforce the contract's product-aware create rules. Raises 422 with a
    clear ``detail`` on the first violation."""
    if priority not in VALID_PRIORITIES:
        raise _unprocessable(
            f"Invalid priority '{priority}'; expected one of {', '.join(VALID_PRIORITIES)}"
        )

    needs_area = False
    needs_assignee = False
    for field in task_creation_fields(task_type):
        ftype = field.get("type")
        required = bool(field.get("required", False))
        if ftype == "area_picker":
            needs_area = needs_area or required
        elif ftype == "assignee_picker":
            needs_assignee = needs_assignee or required
        elif required and field.get("key"):
            # Value-bearing required field must be present & non-empty.
            if not _has_value(custom_fields, field["key"]):
                label = field.get("label") or field["key"]
                raise _unprocessable(f"Missing required field: {label}")

    if needs_area and area_id is None:
        raise _unprocessable("area_id is required for this task type")
    if needs_assignee and assignee_id is None:
        raise _unprocessable("assignee_id is required for this task type")

    if area_id is not None:
        await assert_area_in_product(session, area_id, product.id)
    if assignee_id is not None:
        await assert_member_in_workspace(session, assignee_id, workspace_id)


async def assert_area_in_product(
    session: AsyncSession, area_id: UUID, product_id: UUID
) -> ProductArea:
    area = (
        await session.execute(
            select(ProductArea).where(
                ProductArea.id == area_id, ProductArea.product_id == product_id
            )
        )
    ).scalar_one_or_none()
    if area is None:
        raise _unprocessable("area_id does not belong to this product")
    return area


async def assert_member_in_workspace(
    session: AsyncSession, member_id: UUID, workspace_id: UUID
) -> Member:
    member = (
        await session.execute(
            select(Member).where(Member.id == member_id, Member.workspace_id == workspace_id)
        )
    ).scalar_one_or_none()
    if member is None:
        raise _unprocessable("assignee_id is not a member of this workspace")
    return member


async def assert_deal_in_workspace(
    session: AsyncSession, deal_id: UUID, workspace_id: UUID
) -> Deal:
    """A task's ``deal_id`` must reference a non-deleted, same-workspace deal.
    Raises 404 ("Deal not found") otherwise — a foreign/missing/deleted deal is
    indistinguishable from non-existence (no cross-workspace existence leak)."""
    deal = (
        await session.execute(
            select(Deal).where(
                Deal.id == deal_id,
                Deal.workspace_id == workspace_id,
                Deal.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if deal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deal not found")
    return deal


def validate_status(status_id: str) -> None:
    valid_ids = _valid_status_ids()
    if status_id not in valid_ids:
        valid = ", ".join(sorted(valid_ids))
        raise _unprocessable(f"Invalid status '{status_id}'; expected one of {valid}")


def derive_description(task_type: TaskType, custom_fields: dict[str, Any]) -> str | None:
    """The task's face ``description``, taken from the type's first ``long_text``
    create-field (e.g. bug → «Что произошло», feature → «Что добавить»).

    Task types carry their prose in a per-type custom field, not the ``Task``
    ``description`` column, so the reporter's text never showed on the task's
    face without a manual copy-paste. Mirroring that first long-text field into
    ``description`` at create time fixes that for the web form, the MCP server,
    and agent-created tasks alike. Returns ``None`` when the type has no
    long-text field or the reporter left it blank (caller keeps its own value).
    """
    for field in task_type.create_fields:
        if field.get("type") == "long_text" and field.get("key"):
            value = custom_fields.get(field["key"])
            if isinstance(value, str) and value.strip():
                return value.strip()
            return None
    return None


async def resolve_area_path(session: AsyncSession, area_id: UUID | None) -> str | None:
    if area_id is None:
        return None
    area = (
        await session.execute(select(ProductArea).where(ProductArea.id == area_id))
    ).scalar_one_or_none()
    return area.path if area else None


async def serialize_task(session: AsyncSession, task: Task) -> TaskOut:
    """Build the wire shape, computing the derived ``area_path``."""
    area_path = await resolve_area_path(session, task.area_id)
    return TaskOut(
        id=task.id,
        workspace_id=task.workspace_id,
        product_id=task.product_id,
        type_key=task.type_key,
        title=task.title,
        description=task.description,
        status=task.status,
        priority=task.priority,
        area_id=task.area_id,
        area_path=area_path,
        assignee_id=task.assignee_id,
        reporter_id=task.reporter_id,
        deal_id=task.deal_id,
        company_id=task.company_id,
        parent_id=task.parent_id,
        sprint_id=task.sprint_id,
        start_date=task.start_date,
        due_date=task.due_date,
        estimate_hours=task.estimate_hours,
        board_order=task.board_order,
        custom_fields=task.custom_fields or {},
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


# ---------------------------------------------------------------------------
# Status-change notifications (human-driven, e.g. board drag / Gantt)
# ---------------------------------------------------------------------------


def _status_meta(status_id: str) -> tuple[str, str | None]:
    """``(display_name, category)`` for a status id — from the product config,
    falling back to the default-workflow category when the config omits one."""
    for s in get_workspace_statuses():
        if s["id"] == status_id:
            category = s.get("category") or _FALLBACK_CATEGORY.get(status_id)
            return s.get("name") or status_id, category
    return status_id, _FALLBACK_CATEGORY.get(status_id)


def status_category(status_id: str) -> str | None:
    return _status_meta(status_id)[1]


def _format_status_notification(*, task: Task, status_name: str, actor: Member | None) -> str:
    # Use the workspace's own status label (so a RU workflow reads in RU), with
    # the mover's name for context.
    actor_part = f" — {actor.display_name}" if actor is not None else ""
    return f"“{task.title}” → {status_name}{actor_part}"


async def _resolve_reporter(session: AsyncSession, task: Task) -> Member | None:
    if task.reporter_id is None:
        return None
    return (
        await session.execute(select(Member).where(Member.id == task.reporter_id))
    ).scalar_one_or_none()


async def notify_status_transition(
    session: AsyncSession,
    *,
    task: Task,
    actor: Member | None,
    old_status: str,
    new_status: str,
    channel: notifications.NotificationChannel | None = None,
) -> bool:
    """Best-effort Telegram ping to the task **reporter** when ``task`` enters an
    "in progress" or "done" status. Notifies on category *entry* only (a move
    within the same category is silent), and never raises — a delivery failure
    must not break the status update that triggered it.

    Returns ``True`` if a message was delivered.
    """
    if new_status == old_status:
        return False
    new_name, new_cat = _status_meta(new_status)
    if new_cat not in NOTIFY_ON_CATEGORIES:
        return False
    if status_category(old_status) == new_cat:
        return False  # already in this category — don't re-announce

    reporter = await _resolve_reporter(session, task)
    text = _format_status_notification(task=task, status_name=new_name, actor=actor)
    # Not silent: the user explicitly asked to be pinged on these two transitions.
    return await notifications.dispatch_to_member(
        session,
        member=reporter,
        event=f"status_{new_cat}",
        text=text,
        silent=False,
        channel=channel,
    )


async def notify_assignment(
    session: AsyncSession,
    *,
    task: Task,
    actor: Member | None,
    new_assignee_id: UUID | None,
    channel: notifications.NotificationChannel | None = None,
) -> bool:
    """Best-effort ping to the member a task was just assigned to.

    No ping when the assignee was cleared (``new_assignee_id`` is None) or when
    someone assigns a task to themselves. Never raises — a delivery failure must
    not break the create/patch that triggered it. Returns ``True`` if delivered.
    """
    if new_assignee_id is None:
        return False
    if actor is not None and new_assignee_id == actor.id:
        return False  # self-assignment — no self-ping
    assignee = (
        await session.execute(select(Member).where(Member.id == new_assignee_id))
    ).scalar_one_or_none()
    if assignee is None:
        return False
    actor_part = f" — {actor.display_name}" if actor is not None else ""
    text = f"Вам назначена задача: «{task.title}»{actor_part}"
    return await notifications.dispatch_to_member(
        session,
        member=assignee,
        event="assigned",
        text=text,
        silent=False,
        channel=channel,
    )


async def notify_description_mentions(
    session: AsyncSession,
    *,
    task: Task,
    actor: Member,
    mentioned_member_ids: list[UUID],
    new_description: str | None,
    old_description: str | None,
    channel: notifications.NotificationChannel | None = None,
) -> int:
    """Ping members *newly* @-tagged in a task's description.

    A member is notified only when their «@name» is in ``new_description`` but
    NOT in ``old_description`` — so re-saving a task whose description already
    tagged them doesn't re-notify. Excludes the author, ignores non-workspace
    ids, and is best-effort (never raises). Returns the count delivered.
    """
    ids = {mid for mid in mentioned_member_ids if mid != actor.id}
    if not ids or not new_description:
        return 0
    members = (
        (
            await session.execute(
                select(Member).where(
                    Member.id.in_(ids), Member.workspace_id == task.workspace_id
                )
            )
        )
        .scalars()
        .all()
    )
    old = old_description or ""
    text = f"{actor.display_name} упомянул(а) вас в описании «{task.title}»"
    delivered = 0
    for member in members:
        tag = f"@{member.display_name}"
        if tag in new_description and tag not in old:
            if await notifications.dispatch_to_member(
                session,
                member=member,
                event="mentioned",
                text=text,
                silent=False,
                channel=channel,
            ):
                delivered += 1
    return delivered
