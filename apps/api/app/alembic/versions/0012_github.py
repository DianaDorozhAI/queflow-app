"""Personal GitHub connections and task branches."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def timestamps():
    return [
        sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "github_connection",
        sa.Column("member_id", pg.UUID(), sa.ForeignKey("member.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("github_id", sa.BigInteger(), nullable=False),
        sa.Column("login", sa.String(100), nullable=False),
        sa.Column("encrypted_token", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.BigInteger()),
        *timestamps(),
    )
    op.create_table(
        "task_github_branch",
        sa.Column("id", pg.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("task_id", pg.UUID(), sa.ForeignKey("task.id", ondelete="CASCADE"), nullable=False),
        sa.Column("repository", sa.String(141), nullable=False),
        sa.Column("base", sa.String(255), nullable=False),
        sa.Column("branch", sa.String(255), nullable=False),
        sa.Column("created_by", sa.String(100), nullable=False),
        sa.Column("pull_number", sa.Integer()),
        sa.Column("pull_author", sa.String(100)),
        sa.UniqueConstraint("task_id", "repository", name="uq_task_github_branch_repository"),
        *timestamps(),
    )


def downgrade() -> None:
    op.drop_table("task_github_branch")
    op.drop_table("github_connection")
