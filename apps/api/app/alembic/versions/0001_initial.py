"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-06-09

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
JSONB = pg.JSONB


def _id():
    return sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _timestamps():
    return (
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def upgrade() -> None:
    op.create_table(
        "workspace",
        _id(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("slug", name="uq_workspace_slug"),
    )

    op.create_table(
        "member",
        _id(),
        sa.Column(
            "workspace_id", UUID, sa.ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(16), server_default="human", nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text()),
        sa.Column("password_hash", sa.Text()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("kind in ('human', 'agent')", name="ck_member_kind"),
        sa.UniqueConstraint("workspace_id", "email", name="uq_member_workspace_email"),
    )
    op.create_index("ix_member_workspace_id", "member", ["workspace_id"])

    op.create_table(
        "product",
        _id(),
        sa.Column(
            "workspace_id", UUID, sa.ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("area_levels", JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_product_workspace_id", "product", ["workspace_id"])

    op.create_table(
        "product_area",
        _id(),
        sa.Column(
            "product_id", UUID, sa.ForeignKey("product.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("parent_id", UUID, sa.ForeignKey("product_area.id", ondelete="CASCADE")),
        sa.Column("level_name", sa.Text()),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("path", sa.Text()),
        *_timestamps(),
    )
    op.create_index("ix_product_area_product_id", "product_area", ["product_id"])
    op.create_index("ix_product_area_parent_id", "product_area", ["parent_id"])

    op.create_table(
        "task_type",
        _id(),
        sa.Column(
            "product_id", UUID, sa.ForeignKey("product.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("default_assignee_kind", sa.String(16), server_default="any", nullable=False),
        sa.Column("create_fields", JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("detail_fields", JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "default_assignee_kind in ('human', 'agent', 'any')", name="ck_task_type_assignee_kind"
        ),
        sa.UniqueConstraint("product_id", "key", name="uq_task_type_product_key"),
    )
    op.create_index("ix_task_type_product_id", "task_type", ["product_id"])

    op.create_table(
        "task",
        _id(),
        sa.Column(
            "workspace_id", UUID, sa.ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "product_id", UUID, sa.ForeignKey("product.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("type_key", sa.String(64), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(32), server_default="backlog", nullable=False),
        sa.Column("priority", sa.String(16), server_default="medium", nullable=False),
        sa.Column("area_id", UUID, sa.ForeignKey("product_area.id", ondelete="SET NULL")),
        sa.Column("assignee_id", UUID, sa.ForeignKey("member.id", ondelete="SET NULL")),
        sa.Column("reporter_id", UUID, sa.ForeignKey("member.id", ondelete="SET NULL")),
        sa.Column("due_date", sa.Date()),
        sa.Column("board_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("custom_fields", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("priority in ('low', 'medium', 'high')", name="ck_task_priority"),
    )
    op.create_index("ix_task_workspace_id", "task", ["workspace_id"])
    op.create_index("ix_task_product_id", "task", ["product_id"])
    op.create_index("ix_task_status", "task", ["status"])
    op.create_index("ix_task_area_id", "task", ["area_id"])
    op.create_index("ix_task_assignee_id", "task", ["assignee_id"])
    op.create_index("ix_task_is_deleted", "task", ["is_deleted"])

    op.create_table(
        "comment",
        _id(),
        sa.Column("task_id", UUID, sa.ForeignKey("task.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", UUID, sa.ForeignKey("member.id", ondelete="SET NULL")),
        sa.Column("body", sa.Text(), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_comment_task_id", "comment", ["task_id"])

    op.create_table(
        "attachment",
        _id(),
        sa.Column("task_id", UUID, sa.ForeignKey("task.id", ondelete="CASCADE")),
        sa.Column("comment_id", UUID, sa.ForeignKey("comment.id", ondelete="CASCADE")),
        sa.Column("file_url", sa.Text(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("mime", sa.String(128)),
        sa.Column("size_bytes", sa.BigInteger()),
        sa.Column("uploaded_by", UUID, sa.ForeignKey("member.id", ondelete="SET NULL")),
        *_timestamps(),
        sa.CheckConstraint(
            "(CASE WHEN task_id IS NULL THEN 0 ELSE 1 END) "
            "+ (CASE WHEN comment_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_attachment_one_parent",
        ),
    )
    op.create_index("ix_attachment_task_id", "attachment", ["task_id"])
    op.create_index("ix_attachment_comment_id", "attachment", ["comment_id"])

    op.create_table(
        "agent_session",
        _id(),
        sa.Column("task_id", UUID, sa.ForeignKey("task.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_id", UUID, sa.ForeignKey("member.id", ondelete="CASCADE"), nullable=False),
        sa.Column("state", sa.String(32), server_default="pending", nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "state in ('pending', 'active', 'awaiting_input', 'done', 'error', 'stale')",
            name="ck_agent_session_state",
        ),
    )
    op.create_index("ix_agent_session_task_id", "agent_session", ["task_id"])
    op.create_index("ix_agent_session_agent_id", "agent_session", ["agent_id"])

    op.create_table(
        "agent_activity",
        _id(),
        sa.Column(
            "session_id",
            UUID,
            sa.ForeignKey("agent_session.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("body", sa.Text()),
        *_timestamps(),
        sa.CheckConstraint(
            "type in ('thought', 'action', 'progress', 'elicitation', 'response', 'blocker', 'error')",
            name="ck_agent_activity_type",
        ),
    )
    op.create_index("ix_agent_activity_session_id", "agent_activity", ["session_id"])

    op.create_table(
        "api_key",
        _id(),
        sa.Column("agent_id", UUID, sa.ForeignKey("member.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key_hash", sa.Text(), nullable=False),
        sa.Column("prefix", sa.String(12), nullable=False),
        sa.Column("scopes", JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("rotated_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("key_hash", name="uq_api_key_key_hash"),
    )
    op.create_index("ix_api_key_agent_id", "api_key", ["agent_id"])

    op.create_table(
        "member_channel",
        _id(),
        sa.Column(
            "member_id", UUID, sa.ForeignKey("member.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("prefs", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_member_channel_member_id", "member_channel", ["member_id"])

    op.create_table(
        "webhook",
        _id(),
        sa.Column(
            "workspace_id", UUID, sa.ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("secret", sa.Text(), nullable=False),
        sa.Column("events", JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_webhook_workspace_id", "webhook", ["workspace_id"])


def downgrade() -> None:
    for table in (
        "webhook",
        "member_channel",
        "api_key",
        "agent_activity",
        "agent_session",
        "attachment",
        "comment",
        "task",
        "task_type",
        "product_area",
        "product",
        "member",
        "workspace",
    ):
        op.drop_table(table)
