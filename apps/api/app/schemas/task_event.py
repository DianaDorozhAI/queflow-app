"""Task activity journal response schema.

``TaskEventOut`` is the wire contract for both journal endpoints
(``GET /tasks/{id}/events`` and the workspace feed ``GET /events``). A
front-end is built to these exact field names, so they must not drift.

``task_title``, ``actor_name`` and ``actor_kind`` are DENORMALIZED — they are
not columns on ``task_event`` but are resolved by joining ``Task`` and
``Member`` when serializing, so the log reflects current names without storing
copies.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class TaskEventOut(BaseModel):
    id: UUID
    task_id: UUID
    task_title: str
    actor_id: UUID | None = None
    actor_name: str | None = None
    actor_kind: str | None = None  # "human" | "agent"
    kind: str
    field: str | None = None
    old_value: str | None = None
    new_value: str | None = None
    created_at: datetime
