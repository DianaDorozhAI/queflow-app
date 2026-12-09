"""Personal GitHub authorization and task branches."""
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, uuid_pk


class GitHubIdentity(Base):
    __tablename__ = "github_identity"

    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="CASCADE"), primary_key=True
    )
    github_id: Mapped[int] = mapped_column(BigInteger, index=True)


class GitHubConnection(Base, TimestampMixin):
    __tablename__ = "github_connection"

    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("member.id", ondelete="CASCADE"), primary_key=True
    )
    github_id: Mapped[int] = mapped_column(BigInteger)
    login: Mapped[str] = mapped_column(String(100))
    encrypted_token: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[int | None] = mapped_column(BigInteger)


class TaskGitHubBranch(Base, TimestampMixin):
    __tablename__ = "task_github_branch"
    __table_args__ = (
        UniqueConstraint("task_id", "repository", name="uq_task_github_branch_repository"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task.id", ondelete="CASCADE")
    )
    repository: Mapped[str] = mapped_column(String(141))
    base: Mapped[str] = mapped_column(String(255))
    branch: Mapped[str] = mapped_column(String(255))
    created_by: Mapped[str] = mapped_column(String(100))
    pull_number: Mapped[int | None] = mapped_column(Integer)
    pull_author: Mapped[str | None] = mapped_column(String(100))
    rule_review: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class GitHubRuleDelivery(Base, TimestampMixin):
    __tablename__ = "github_rule_delivery"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task_github_branch.id", ondelete="CASCADE"), index=True,
    )
    action: Mapped[str] = mapped_column(String(12))
    head: Mapped[str] = mapped_column(String(40))
    base: Mapped[str] = mapped_column(String(40))
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(12), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    review: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
