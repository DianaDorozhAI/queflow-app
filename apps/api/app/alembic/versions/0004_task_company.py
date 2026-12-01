"""task.company_id — link a task to a CRM company (the synced RIQ client / DB)

Revision ID: 0004
Revises: 0003
Create Date: 2026-06-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)


def upgrade() -> None:
    # Optional link from a task to a CRM company (the synced RIQ client; 1 client
    # = 1 DB). Nullable; SET NULL so deleting a company detaches its tasks.
    op.add_column(
        "task",
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey("company.id", name="fk_task_company_id", ondelete="SET NULL"),
        ),
    )
    op.create_index("ix_task_company_id", "task", ["company_id"])


def downgrade() -> None:
    op.drop_index("ix_task_company_id", table_name="task")
    op.drop_constraint("fk_task_company_id", "task", type_="foreignkey")
    op.drop_column("task", "company_id")
