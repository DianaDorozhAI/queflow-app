"""Comment-thread domain logic: @-mention notifications.

A comment may @-tag workspace members (``mentioned_member_ids`` on the create
body). Each tagged member — except the author — is pinged over their registered
channel (Telegram, else the console adapter) via the shared best-effort
:func:`notifications.dispatch_to_member`. Mentions are not persisted; this is a
fire-and-forget notification at create time.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Member, Task
from app.services import notifications


def _snippet(body: str, limit: int = 140) -> str:
    """One-line preview of the comment for the notification text."""
    flat = " ".join(body.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


async def notify_mentions(
    session: AsyncSession,
    *,
    task: Task,
    author: Member,
    mentioned_member_ids: list[UUID],
    body: str,
    channel: notifications.NotificationChannel | None = None,
) -> int:
    """Ping each @-tagged member (except the author) that they were mentioned in
    a comment on ``task``.

    Non-workspace ids are silently ignored (a stale mention must not break the
    comment). Best-effort end-to-end — never raises; returns the number of
    notifications delivered.
    """
    ids = {mid for mid in mentioned_member_ids if mid != author.id}
    if not ids:
        return 0
    members = (
        (
            await session.execute(
                select(Member).where(
                    Member.id.in_(ids),
                    Member.workspace_id == task.workspace_id,
                )
            )
        )
        .scalars()
        .all()
    )
    if not members:
        return 0

    text = f"{author.display_name} упомянул(а) вас в «{task.title}»: {_snippet(body)}"
    delivered = 0
    for member in members:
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
