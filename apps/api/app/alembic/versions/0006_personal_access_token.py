"""personal_access_token — durable, revocable PATs for human members

A long-lived credential that authenticates to the same human REST API as a
login JWT (but never expires), so an automation client can reach the full
task/CRM API directly. Raw token ``qfpat_<prefix>_<secret>``; only the sha256
hash is stored.

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-07

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "personal_access_token",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "member_id",
            UUID,
            sa.ForeignKey("member.id", name="fk_pat_member_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("name", sa.String(120)),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.UniqueConstraint("token_hash", name="uq_personal_access_token_token_hash"),
    )
    op.create_index("ix_personal_access_token_member_id", "personal_access_token", ["member_id"])
    op.create_index("ix_personal_access_token_prefix", "personal_access_token", ["prefix"])


def downgrade() -> None:
    op.drop_index("ix_personal_access_token_prefix", table_name="personal_access_token")
    op.drop_index("ix_personal_access_token_member_id", table_name="personal_access_token")
    op.drop_table("personal_access_token")
