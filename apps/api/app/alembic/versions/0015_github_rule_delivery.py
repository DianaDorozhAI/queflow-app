"""Persist PR-triggered rule reviews and delivery retries."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "github_rule_delivery",
        sa.Column("id", pg.UUID(), primary_key=True),
        sa.Column("branch_id", pg.UUID(), sa.ForeignKey("task_github_branch.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("head", sa.String(40), nullable=False),
        sa.Column("base", sa.String(40), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review", pg.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_github_rule_delivery_branch_id", "github_rule_delivery", ["branch_id"])
    op.create_index("ix_github_rule_delivery_next_run_at", "github_rule_delivery", ["next_run_at"])


def downgrade() -> None:
    op.drop_table("github_rule_delivery")
