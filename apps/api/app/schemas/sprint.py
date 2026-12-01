"""Sprint request/response schemas (create, patch, output, stats, burndown)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SprintCreate(BaseModel):
    product_id: UUID
    company_id: UUID | None = None
    name: str = Field(min_length=1, max_length=120)
    goal: str | None = None
    starts_on: date
    ends_on: date
    # Omit for "not set" — a sprint without a stated capacity shows no capacity
    # bar rather than a full one.
    capacity_hours: Decimal | None = Field(default=None, ge=0, le=100_000)
    state: str | None = None  # planned (default) | active | closed

    @model_validator(mode="after")
    def _check_window(self) -> SprintCreate:
        if self.ends_on < self.starts_on:
            raise ValueError("Sprint end date is before its start date")
        return self


class SprintPatch(BaseModel):
    """Every field optional — only provided keys are applied."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    company_id: UUID | None = None
    goal: str | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    capacity_hours: Decimal | None = Field(default=None, ge=0, le=100_000)
    state: str | None = None


class SprintClose(BaseModel):
    """Close a sprint, deciding where its unfinished tasks go.

    ``move_to_sprint_id`` null = send the leftovers back to the backlog (their
    ``sprint_id`` is cleared). Tasks are never silently left in a closed sprint:
    that would hide work from both boards.
    """

    move_to_sprint_id: UUID | None = None


class SprintStats(BaseModel):
    """Counts the sprint panel shows. ``unestimated`` is surfaced separately so
    a sprint whose tasks are half-estimated can't read as nearly done."""

    tasks: int
    done: int
    estimated_hours: Decimal
    done_hours: Decimal
    unestimated: int


class SprintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    product_id: UUID
    company_id: UUID | None = None
    name: str
    goal: str | None = None
    starts_on: date
    ends_on: date
    state: str
    capacity_hours: Decimal | None = None
    closed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    # Present on list/detail responses; the panel reads it without a second call.
    stats: SprintStats | None = None


class BurndownPoint(BaseModel):
    day: date
    """Estimated hours still open at the end of this day."""
    remaining_hours: Decimal
    """The straight ideal line from the sprint's total down to zero."""
    ideal_hours: Decimal


class SprintBurndown(BaseModel):
    sprint_id: UUID
    total_hours: Decimal
    capacity_hours: Decimal | None = None
    unestimated: int
    points: list[BurndownPoint]
    """True once the window has days past today — the tail is not yet real."""
    truncated_at: date | None = None
