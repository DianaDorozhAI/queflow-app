"""Task activity journal — an append-only log of every task change.

One ``TaskEvent`` row per change (create, status change, completion, field edit,
assignment, delete), recorded by whoever made it — a human member OR an agent
(``actor_id`` → ``member.id``). The values are stored as opaque strings
(``old_value`` / ``new_value``) so a single table covers every field; the
front-end renders them per ``kind`` / ``field``.

Denormalized read fields (task title, actor name/kind) are NOT stored here —
they're resolved by a JOIN at serialization time (see ``app.schemas.task_event``
and the journal endpoints), so the log never goes stale when a task or member is
renamed.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, uuid_pk


class TaskEvent(Base):
    """A single entry in the task activity journal.

    No ``TimestampMixin``: the journal is append-only (rows are never updated),
    so only an indexed ``created_at`` is needed — not an ``updated_at``.
    """

    __tablename__ = "task_event"

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # The task this event is about. CASCADE: deleting a task hard-removes its
    # journal (the "deleted" event is a *soft* delete, so it still records).
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("task.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Who made the change — a human member or an agent member. SET NULL so the
    # journal survives the actor being removed (the entry stays, "by" is unknown).
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="SET NULL")
    )
    # What happened: created | status_changed | completed | reopened | assigned |
    # unassigned | field_changed | deleted.
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    # Which field changed (e.g. "status", "priority", "assignee_id"); null for
    # whole-task events like "created" / "deleted".
    field: Mapped[str | None] = mapped_column(String(64))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
