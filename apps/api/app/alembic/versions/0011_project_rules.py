"""Project-level rules saved from task decisions."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_rule",
        sa.Column("id", pg.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("product_id", pg.UUID(), sa.ForeignKey("product.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_task_id", pg.UUID(), sa.ForeignKey("task.id", ondelete="SET NULL")),
        sa.Column("created_by_id", pg.UUID(), sa.ForeignKey("member.id", ondelete="SET NULL")),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(2083)),
        sa.Column("is_archived", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_project_rule_product_id", "project_rule", ["product_id"])


def downgrade() -> None:
    op.drop_table("project_rule")
