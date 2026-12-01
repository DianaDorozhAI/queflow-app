"""Agent dispatch: sessions, activities, API keys, channels, webhooks."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, uuid_pk

SESSION_STATES = ("pending", "active", "awaiting_input", "done", "error", "stale")
ACTIVITY_TYPES = ("thought", "action", "progress", "elicitation", "response", "blocker", "error")


class AgentSession(Base, TimestampMixin):
    """One run of an agent on a task (created_at == started)."""

    __tablename__ = "agent_session"
    __table_args__ = (CheckConstraint(f"state in {SESSION_STATES}", name="ck_agent_session_state"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="CASCADE"), nullable=False, index=True
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")


class AgentActivity(Base, TimestampMixin):
    __tablename__ = "agent_activity"
    __table_args__ = (CheckConstraint(f"type in {ACTIVITY_TYPES}", name="ck_agent_activity_type"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agent_session.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)


class ApiKey(Base, TimestampMixin):
    """Per-agent credential. The raw key is shown once; only the hash is stored."""

    __tablename__ = "api_key"

    id: Mapped[uuid.UUID] = uuid_pk()
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    prefix: Mapped[str] = mapped_column(String(12), nullable=False)  # non-secret lookup hint
    scopes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PersonalAccessToken(Base, TimestampMixin):
    """A durable, revocable API token for a *human* member — full human-API
    access with no browser session and no expiry (unlike a login JWT).

    Raw token format ``qfpat_<prefix>_<secret>`` — a distinct scheme tag from
    agent keys (``qf_...``) so the two can never be confused. Only the sha256
    hash is stored; the raw token is shown once at creation."""

    __tablename__ = "personal_access_token"

    id: Mapped[uuid.UUID] = uuid_pk()
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # lookup hint
    name: Mapped[str | None] = mapped_column(String(120))  # human-readable label
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MemberChannel(Base, TimestampMixin):
    """Where to notify a member. Silent by default; per-event sound is in prefs."""

    __tablename__ = "member_channel"

    id: Mapped[uuid.UUID] = uuid_pk()
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(32), nullable=False)  # telegram | slack | email
    address: Mapped[str] = mapped_column(Text, nullable=False)  # e.g. telegram chat_id
    prefs: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class Webhook(Base, TimestampMixin):
    __tablename__ = "webhook"

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    secret: Mapped[str] = mapped_column(Text, nullable=False)  # HMAC signing secret
    events: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
