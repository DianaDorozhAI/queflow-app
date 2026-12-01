"""Attachment response schema (upload result + list rows)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AttachmentOut(BaseModel):
    """An attachment's metadata. The bytes are fetched separately via the
    ``.../attachments/{id}/download`` route (or, for agents, the MCP
    ``read_attachment`` tool)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID | None = None
    comment_id: UUID | None = None
    filename: str
    mime: str | None = None
    size_bytes: int | None = None
    uploaded_by: UUID | None = None
    created_at: datetime
