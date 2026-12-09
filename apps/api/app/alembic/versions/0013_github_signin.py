"""Separate verified GitHub identities from revocable repository connections."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "github_identity",
        sa.Column("member_id", pg.UUID(), sa.ForeignKey("member.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("github_id", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_github_identity_github_id", "github_identity", ["github_id"])
    op.execute(
        "INSERT INTO github_identity (member_id, github_id) "
        "SELECT member_id, github_id FROM github_connection"
    )


def downgrade() -> None:
    op.drop_table("github_identity")
