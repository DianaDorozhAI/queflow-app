"""Store project check configuration and the latest review for a task branch."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_rule", sa.Column("check_config", JSONB(), nullable=True))
    op.add_column("task_github_branch", sa.Column("rule_review", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("task_github_branch", "rule_review")
    op.drop_column("project_rule", "check_config")
