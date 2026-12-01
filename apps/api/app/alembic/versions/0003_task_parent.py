"""task.parent_id — group tasks under a parent "process" task (Epic-like)

Revision ID: 0003
Revises: 0002
Create Date: 2026-06-16

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)


def upgrade() -> None:
    # Self-referential link: a task may belong to a parent "process" task that
    # groups it (Epic → Stories). Nullable; SET NULL so deleting a process
    # detaches its children rather than deleting them.
    op.add_column(
        "task",
        sa.Column(
            "parent_id",
            UUID,
            sa.ForeignKey("task.id", name="fk_task_parent_id", ondelete="SET NULL"),
        ),
    )
    op.create_index("ix_task_parent_id", "task", ["parent_id"])


def downgrade() -> None:
    op.drop_index("ix_task_parent_id", table_name="task")
    op.drop_constraint("fk_task_parent_id", "task", type_="foreignkey")
    op.drop_column("task", "parent_id")
