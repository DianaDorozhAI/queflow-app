"""Store the signed GitHub entitlement on its Queflow workspace."""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspace", sa.Column("github_license", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspace", "github_license")
