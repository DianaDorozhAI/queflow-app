"""Store project documents and link their rules back to the original file."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "context_document",
        sa.Column("id", pg.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("product_id", pg.UUID(), sa.ForeignKey("product.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("file_url", sa.String(160), nullable=False),
        sa.Column("tags", pg.JSONB(), nullable=False),
        sa.Column("use_for_ai", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_context_document_product_id", "context_document", ["product_id"])
    op.add_column("project_rule", sa.Column("source_document_id", pg.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_project_rule_source_document", "project_rule", "context_document",
        ["source_document_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_project_rule_source_document", "project_rule", type_="foreignkey")
    op.drop_column("project_rule", "source_document_id")
    op.drop_table("context_document")
