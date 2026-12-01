"""sprint table + task.sprint_id / start_date / estimate_hours

Adds the time frame the roadmap needs: a dated sprint window with a goal and an
optional capacity, plus three task columns — the sprint link, a *planned* start
(distinct from ``created_at``, which only records when the task was entered),
and an effort estimate that sprint capacity math reads.

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-01

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "sprint",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "workspace_id",
            UUID,
            sa.ForeignKey("workspace.id", name="fk_sprint_workspace_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            UUID,
            sa.ForeignKey("product.id", name="fk_sprint_product_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("goal", sa.Text()),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default="planned"),
        # NULL = capacity not set. Never defaulted to 0 — "no capacity" and
        # "zero capacity" say different things to whoever reads the sprint.
        sa.Column("capacity_hours", sa.Numeric(7, 2)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("state in ('planned', 'active', 'closed')", name="ck_sprint_state"),
        sa.CheckConstraint("ends_on >= starts_on", name="ck_sprint_dates"),
    )
    op.create_index("ix_sprint_workspace_id", "sprint", ["workspace_id"])
    op.create_index("ix_sprint_product_id", "sprint", ["product_id"])
    op.create_index("ix_sprint_state", "sprint", ["state"])

    op.add_column(
        "task",
        sa.Column(
            "sprint_id",
            UUID,
            sa.ForeignKey("sprint.id", name="fk_task_sprint_id", ondelete="SET NULL"),
        ),
    )
    op.create_index("ix_task_sprint_id", "task", ["sprint_id"])
    op.add_column("task", sa.Column("start_date", sa.Date()))
    op.add_column("task", sa.Column("estimate_hours", sa.Numeric(6, 2)))


def downgrade() -> None:
    op.drop_column("task", "estimate_hours")
    op.drop_column("task", "start_date")
    op.drop_index("ix_task_sprint_id", table_name="task")
    op.drop_constraint("fk_task_sprint_id", "task", type_="foreignkey")
    op.drop_column("task", "sprint_id")

    op.drop_index("ix_sprint_state", table_name="sprint")
    op.drop_index("ix_sprint_product_id", table_name="sprint")
    op.drop_index("ix_sprint_workspace_id", table_name="sprint")
    op.drop_table("sprint")
