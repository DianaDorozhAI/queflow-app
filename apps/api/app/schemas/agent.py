"""Agent dispatch schemas: agent admin, API keys, agent task events, channels.

The raw API key is present **only** in the create/rotate responses
(``KeyCreated``); every list shape omits it (and the hash). Mirrors the
Increment-2 schema style (``from_attributes`` for ORM-backed reads, explicit
request bodies)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.task import TaskOut

# Agent event types accepted on POST /agent/tasks/{id}/events (wire vocabulary).
# Note: ``question`` maps to the ``elicitation`` activity type on storage.
AgentEventType = Literal["thought", "action", "progress", "question", "blocker", "done"]


# --- Agent admin (human JWT) ------------------------------------------------
class AgentCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)


class AgentOut(BaseModel):
    """An agent member plus how many keys it has (for the admin list)."""

    id: UUID
    kind: str = "agent"
    display_name: str
    key_count: int = 0


# --- API keys ---------------------------------------------------------------
class KeyIssueRequest(BaseModel):
    # Each scope is a short token; cap length per item and the list size so an
    # issue request can't store unbounded scope data.
    scopes: list[Annotated[str, Field(max_length=64)]] = Field(
        default_factory=list, max_length=32
    )


class KeyCreated(BaseModel):
    """Returned once on create/rotate. ``raw_key`` is never persisted or shown again."""

    id: UUID
    raw_key: str
    prefix: str


class KeyOut(BaseModel):
    """A key as listed — never includes the hash or the raw secret."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    prefix: str
    is_active: bool
    last_used_at: datetime | None = None
    created_at: datetime


# --- Agent task API (agent API key) -----------------------------------------
class AgentSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    state: str


class AgentActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: str
    body: str | None = None
    created_at: datetime


class AgentTaskDetail(BaseModel):
    """``GET /agent/tasks/{id}`` — the task plus its session + activity log."""

    task: TaskOut
    session: AgentSessionOut | None = None
    activities: list[AgentActivityOut] = Field(default_factory=list)


class TaskActivityOut(BaseModel):
    """``GET /tasks/{id}/activity`` — the human-readable view of an agent's work
    on a task (session state + activity timeline). Same data as
    ``AgentTaskDetail`` without the task body, since the human already has it."""

    session: AgentSessionOut | None = None
    activities: list[AgentActivityOut] = Field(default_factory=list)


class AgentEventRequest(BaseModel):
    type: AgentEventType
    # Bounded so a runaway agent can't store unbounded text / send an oversized
    # Telegram message.
    body: str | None = Field(default=None, max_length=8000)


class AgentEventResponse(BaseModel):
    activity: AgentActivityOut
    session_state: str


# --- Personal access tokens (durable human-API credential) ------------------
class PatCreate(BaseModel):
    # Optional human label so a caller can tell tokens apart when listing.
    name: str | None = Field(default=None, max_length=120)


class PatCreated(BaseModel):
    """Returned once on create. ``raw_token`` is never persisted or shown again."""

    id: UUID
    raw_token: str
    prefix: str
    name: str | None = None


class PatOut(BaseModel):
    """A token as listed — never includes the hash or the raw secret."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    prefix: str
    name: str | None = None
    is_active: bool
    last_used_at: datetime | None = None
    created_at: datetime


# --- Member channels --------------------------------------------------------
class ChannelCreate(BaseModel):
    channel: str = Field(min_length=1, max_length=32)  # telegram | slack | email
    address: str = Field(min_length=1, max_length=256)  # e.g. telegram chat_id


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    channel: str
    address: str
    created_at: datetime
