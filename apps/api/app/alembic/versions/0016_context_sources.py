"""Associate project rules with source files and destination tasks."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "project_rule",
        sa.Column("source_attachment_id", pg.UUID(), nullable=True),
    )
    op.create_foreign_key(
        "fk_project_rule_source_attachment",
        "project_rule", "attachment", ["source_attachment_id"], ["id"], ondelete="SET NULL",
    )
    op.create_table(
        "task_rule_link",
        sa.Column("task_id", pg.UUID(), sa.ForeignKey("task.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("rule_id", pg.UUID(), sa.ForeignKey("project_rule.id", ondelete="CASCADE"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("task_rule_link")
    op.drop_constraint("fk_project_rule_source_attachment", "project_rule", type_="foreignkey")
    op.drop_column("project_rule", "source_attachment_id")
