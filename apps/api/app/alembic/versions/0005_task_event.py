"""task_event — append-only task activity journal

Records every task change (create, status change, completion, field edit,
assignment, delete) by whoever made it (human member OR agent member).

Revision ID: 0005
Revises: 0004
Create Date: 2026-06-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "task_event",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "workspace_id",
            UUID,
            sa.ForeignKey("workspace.id", name="fk_task_event_workspace_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "task_id",
            UUID,
            sa.ForeignKey("task.id", name="fk_task_event_task_id", ondelete="CASCADE"),
            nullable=False,
        ),
        # SET NULL so the journal entry survives the actor being removed.
        sa.Column(
            "actor_id",
            UUID,
            sa.ForeignKey("member.id", name="fk_task_event_actor_id", ondelete="SET NULL"),
        ),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("field", sa.String(64)),
        sa.Column("old_value", sa.Text()),
        sa.Column("new_value", sa.Text()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_task_event_task_id", "task_event", ["task_id"])
    op.create_index("ix_task_event_workspace_id", "task_event", ["workspace_id"])
    op.create_index("ix_task_event_created_at", "task_event", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_task_event_created_at", table_name="task_event")
    op.drop_index("ix_task_event_workspace_id", table_name="task_event")
    op.drop_index("ix_task_event_task_id", table_name="task_event")
    op.drop_table("task_event")
