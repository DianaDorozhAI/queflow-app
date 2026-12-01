"""crm-light: company, contact, deal + task.deal_id link

Revision ID: 0002
Revises: 0001
Create Date: 2026-06-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)


def _id():
    return sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _timestamps():
    return (
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def upgrade() -> None:
    op.create_table(
        "company",
        _id(),
        sa.Column(
            "workspace_id", UUID, sa.ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("domain", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_company_workspace_id", "company", ["workspace_id"])
    op.create_index("ix_company_is_deleted", "company", ["is_deleted"])

    op.create_table(
        "contact",
        _id(),
        sa.Column(
            "workspace_id", UUID, sa.ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("company_id", UUID, sa.ForeignKey("company.id", ondelete="SET NULL")),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text()),
        sa.Column("phone", sa.Text()),
        sa.Column("title", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_contact_workspace_id", "contact", ["workspace_id"])
    op.create_index("ix_contact_company_id", "contact", ["company_id"])
    op.create_index("ix_contact_is_deleted", "contact", ["is_deleted"])

    op.create_table(
        "deal",
        _id(),
        sa.Column(
            "workspace_id", UUID, sa.ForeignKey("workspace.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("company_id", UUID, sa.ForeignKey("company.id", ondelete="SET NULL")),
        sa.Column("contact_id", UUID, sa.ForeignKey("contact.id", ondelete="SET NULL")),
        sa.Column("stage", sa.String(32), server_default="lead", nullable=False),
        sa.Column("value", sa.Numeric(14, 2)),
        sa.Column("currency", sa.String(8)),
        sa.Column("owner_id", UUID, sa.ForeignKey("member.id", ondelete="SET NULL")),
        sa.Column("expected_close", sa.Date()),
        sa.Column("notes", sa.Text()),
        sa.Column("board_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_deal_workspace_id", "deal", ["workspace_id"])
    op.create_index("ix_deal_company_id", "deal", ["company_id"])
    op.create_index("ix_deal_stage", "deal", ["stage"])
    op.create_index("ix_deal_is_deleted", "deal", ["is_deleted"])

    # Link tasks to deals (nullable; SET NULL on deal delete).
    op.add_column(
        "task",
        sa.Column(
            "deal_id",
            UUID,
            sa.ForeignKey("deal.id", name="fk_task_deal_id", ondelete="SET NULL"),
        ),
    )
    op.create_index("ix_task_deal_id", "task", ["deal_id"])


def downgrade() -> None:
    op.drop_index("ix_task_deal_id", table_name="task")
    op.drop_constraint("fk_task_deal_id", "task", type_="foreignkey")
    op.drop_column("task", "deal_id")
    for table in ("deal", "contact", "company"):
        op.drop_table(table)
