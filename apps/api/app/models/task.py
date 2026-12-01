"""Tasks, comments, attachments."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, uuid_pk

# Extensible enums are TEXT + CHECK (a new value is a single statement; no ALTER TYPE).
DEFAULT_STATUSES = ("backlog", "todo", "in_progress", "awaiting_review", "review", "done")
PRIORITIES = ("low", "medium", "high")


class Task(Base, TimestampMixin):
    __tablename__ = "task"
    __table_args__ = (CheckConstraint(f"priority in {PRIORITIES}", name="ck_task_priority"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type_key: Mapped[str] = mapped_column(String(64), nullable=False)  # references TaskType.key
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # status is validated against the product's workflow (defaults: DEFAULT_STATUSES).
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="backlog", index=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product_area.id", ondelete="SET NULL"), index=True
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="SET NULL"), index=True
    )
    reporter_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="SET NULL")
    )
    # Optional link to a CRM deal (Phase 4). Validated same-workspace + non-deleted
    # in the service layer; SET NULL so deleting a deal detaches its tasks.
    deal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("deal.id", ondelete="SET NULL"), index=True
    )
    # Optional link to a CRM company — the synced RIQ client (1 client = 1 DB).
    # Lets a task target a specific client/database. SET NULL so deleting a
    # company detaches its tasks rather than deleting them.
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id", ondelete="SET NULL"), index=True
    )
    # Optional link to a parent "process" task — a process (task of type
    # "process") groups child tasks, Epic-like. SET NULL so deleting a process
    # detaches its children rather than deleting them.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task.id", ondelete="SET NULL"), index=True
    )
    # Optional link to the sprint this task is planned into. SET NULL so
    # deleting a sprint returns its tasks to the backlog rather than deleting
    # them. A task's sprint (when) is independent of its process (what).
    sprint_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sprint.id", ondelete="SET NULL"), index=True
    )
    # Planned start. Distinct from created_at (the day the task was *entered*):
    # the roadmap draws a real plan only where someone stated one, and a bar
    # falling back to created_at is marked as inferred rather than shown as plan.
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    # Effort estimate in hours. NULL = not estimated, which sprint capacity math
    # counts separately — never as 0 (that would make a half-estimated sprint
    # look nearly burnt down).
    estimate_hours: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    board_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Typed values for this task_type's fields.
    custom_fields: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)


class Comment(Base, TimestampMixin):
    __tablename__ = "comment"

    id: Mapped[uuid.UUID] = uuid_pk()
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)


class Attachment(Base, TimestampMixin):
    __tablename__ = "attachment"
    __table_args__ = (
        # Exactly one parent: a task XOR a comment. Written with portable CASE
        # expressions (not Postgres ``::int`` casts) so the same DDL compiles on
        # both PostgreSQL (prod) and SQLite (dev/test create_all).
        CheckConstraint(
            "(CASE WHEN task_id IS NULL THEN 0 ELSE 1 END) "
            "+ (CASE WHEN comment_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_attachment_one_parent",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task.id", ondelete="CASCADE"), index=True
    )
    comment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comment.id", ondelete="CASCADE"), index=True
    )
    file_url: Mapped[str] = mapped_column(Text, nullable=False)  # storage key / URL
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    mime: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="SET NULL")
    )
