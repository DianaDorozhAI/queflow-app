"""Product / area-tree / task-type / status response schemas."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ProductSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    area_levels: list[str]


class AreaNode(BaseModel):
    """A node in the product's area tree (recursive)."""

    id: UUID
    name: str
    level_name: str | None = None
    children: list[AreaNode] = []


class TaskTypeOut(BaseModel):
    """A task type as the create form consumes it.

    ``create_fields`` / ``detail_fields`` are passed through verbatim as the
    raw field objects from the product-structure config (the frontend renders
    them dynamically), so they are typed as free-form dicts here.
    """

    key: str
    name: str
    description: str | None = None
    default_assignee_kind: str = "any"
    create_fields: list[dict[str, Any]] = []
    detail_fields: list[dict[str, Any]] = []


class StatusOut(BaseModel):
    id: str
    name: str
    category: str | None = None
