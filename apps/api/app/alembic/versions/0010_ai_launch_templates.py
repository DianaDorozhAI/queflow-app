"""Reusable agent selections for task runs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_launch_template",
        sa.Column("id", pg.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "owner_id", pg.UUID(), sa.ForeignKey("member.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column(
            "worker_id", pg.UUID(),
            sa.ForeignKey("managed_agent.agent_id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "reviewer_id", pg.UUID(),
            sa.ForeignKey("managed_agent.agent_id", ondelete="CASCADE"), nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("worker_id <> reviewer_id", name="ck_ai_launch_template_distinct_agents"),
    )
    op.create_index("ix_ai_launch_template_owner_id", "ai_launch_template", ["owner_id"])


def downgrade() -> None:
    op.drop_table("ai_launch_template")
