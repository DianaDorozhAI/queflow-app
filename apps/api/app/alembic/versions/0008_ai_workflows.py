"""Managed model connections, profiles and workflow attempts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def timestamps():
    return [
        sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "model_connection",
        sa.Column(
            "owner_id", pg.UUID(), sa.ForeignKey("member.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("encrypted_key", sa.Text(), nullable=False),
        sa.Column("default_model", sa.String(120), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "managed_agent",
        sa.Column(
            "agent_id", pg.UUID(), sa.ForeignKey("member.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "owner_id", pg.UUID(), sa.ForeignKey("member.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("model", sa.String(120)),
        *timestamps(),
    )
    op.create_index("ix_managed_agent_owner_id", "managed_agent", ["owner_id"])
    op.create_table(
        "ai_attempt",
        sa.Column("id", pg.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "task_id", pg.UUID(), sa.ForeignKey("task.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "owner_id", pg.UUID(), sa.ForeignKey("member.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("snapshot", pg.JSONB(), nullable=False),
        sa.Column("draft", sa.Text()),
        sa.Column("review", pg.JSONB()),
        sa.Column("feedback", sa.Text()),
        sa.Column("error", sa.String(48)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("task_id", "number", name="uq_ai_attempt_number"),
        *timestamps(),
    )
    op.create_index("ix_ai_attempt_state", "ai_attempt", ["state"])


def downgrade() -> None:
    op.drop_table("ai_attempt")
    op.drop_table("managed_agent")
    op.drop_table("model_connection")
