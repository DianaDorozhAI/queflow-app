"""Sprints — the time frame a task is planned into.

A sprint is a dated window (``starts_on`` … ``ends_on``) with a goal and an
optional team capacity. Tasks point at it via ``task.sprint_id``; the roadmap /
Gantt view draws sprints as a band above the time axis.

Deliberately separate from a "process" task (the Epic-like ``task.parent_id``
container): a process says *what* a task is part of, a sprint says *when* it is
planned. A task belongs to both independently.

``state`` is TEXT + CHECK (not a native enum) so a new value is one statement.
``capacity_hours`` is nullable on purpose — NULL means "not set", which the UI
must render as such rather than as 0 (a 0-capacity sprint would read as an
overloaded one).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, uuid_pk

SPRINT_STATES = ("planned", "active", "closed")


class Sprint(Base, TimestampMixin):
    __tablename__ = "sprint"
    __table_args__ = (
        CheckConstraint(f"state in {SPRINT_STATES}", name="ck_sprint_state"),
        CheckConstraint("ends_on >= starts_on", name="ck_sprint_dates"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id", ondelete="SET NULL"), index=True
    )
    goal: Mapped[str | None] = mapped_column(Text)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="planned", index=True)
    # Team capacity for the window, in hours. NULL = not set (never 0).
    capacity_hours: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
