"""Task request/response schemas (create, patch, list/detail output)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.attachment import AttachmentOut


class TaskCreate(BaseModel):
    product_id: UUID
    type_key: str
    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    # Initial workflow status. Optional — validated against the product's
    # workflow in the service; defaults to "backlog" when omitted.
    status: str | None = None
    priority: str = "medium"
    area_id: UUID | None = None
    assignee_id: UUID | None = None
    deal_id: UUID | None = None
    company_id: UUID | None = None  # target client (synced CRM company / its DB)
    parent_id: UUID | None = None  # belongs to a parent "process" task
    sprint_id: UUID | None = None  # the sprint this task is planned into
    # Planned start. Left null the roadmap marks the bar as inferred rather
    # than drawing created_at as if it were a plan.
    start_date: date | None = None
    due_date: date | None = None
    estimate_hours: Decimal | None = Field(default=None, ge=0, le=10_000)
    custom_fields: dict[str, Any] = Field(default_factory=dict)


class TaskPatch(BaseModel):
    """Every field optional — only provided keys are applied.

    ``model_fields_set`` is used by the service to distinguish "set to null"
    from "absent", so e.g. clearing an assignee is possible.
    """

    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    status: str | None = None
    priority: str | None = None
    area_id: UUID | None = None
    assignee_id: UUID | None = None
    deal_id: UUID | None = None
    company_id: UUID | None = None  # set/clear the target client (null = none)
    parent_id: UUID | None = None  # move under / out of a process (null = none)
    sprint_id: UUID | None = None  # plan into / pull out of a sprint (null = backlog)
    start_date: date | None = None  # planned start (Gantt drag writes this)
    due_date: date | None = None
    estimate_hours: Decimal | None = Field(default=None, ge=0, le=10_000)
    board_order: int | None = None
    custom_fields: dict[str, Any] | None = None
    # Members newly @-tagged in the description — notified in the service, never
    # written to the Task (a transient field, skipped in the patch-apply loop).
    mentioned_member_ids: list[UUID] = Field(default_factory=list)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)
    # Members @-tagged in the body. Validated as workspace members in the
    # service; each (except the author) is notified. Not persisted — highlighting
    # is derived client-side from the body text + member list.
    mentioned_member_ids: list[UUID] = Field(default_factory=list)

    @field_validator("body")
    @classmethod
    def _strip_body(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Comment body must not be blank")
        return v


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID
    author_id: UUID | None = None
    body: str
    attachments: list[AttachmentOut] = []
    created_at: datetime
    updated_at: datetime


class TaskOut(BaseModel):
    """Full task response (response_model). ``area_path`` is derived, not stored
    on the wire shape directly — the service computes it from the area row."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    product_id: UUID
    type_key: str
    title: str
    description: str | None = None
    status: str
    priority: str
    area_id: UUID | None = None
    area_path: str | None = None
    assignee_id: UUID | None = None
    reporter_id: UUID | None = None
    deal_id: UUID | None = None
    company_id: UUID | None = None
    parent_id: UUID | None = None
    sprint_id: UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    estimate_hours: Decimal | None = None
    board_order: int
    custom_fields: dict[str, Any] = {}
    created_at: datetime
    updated_at: datetime
