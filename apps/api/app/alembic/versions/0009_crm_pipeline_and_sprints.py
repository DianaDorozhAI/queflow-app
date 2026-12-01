"""Workspace CRM pipelines and company-linked sprints."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspace", sa.Column("crm_stages", pg.JSONB(), nullable=True))
    op.add_column("sprint", sa.Column("company_id", pg.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_sprint_company", "sprint", "company", ["company_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_sprint_company_id", "sprint", ["company_id"])


def downgrade() -> None:
    op.execute(
        "UPDATE deal SET stage = 'lead' "
        "WHERE stage NOT IN ('lead', 'qualified', 'proposal', 'won', 'lost')"
    )
    op.drop_index("ix_sprint_company_id", table_name="sprint")
    op.drop_constraint("fk_sprint_company", "sprint", type_="foreignkey")
    op.drop_column("sprint", "company_id")
    op.drop_column("workspace", "crm_stages")
