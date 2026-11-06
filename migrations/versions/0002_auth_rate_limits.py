"""Shared authentication throttling for all web workers."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_rate_limits",
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.CheckConstraint("attempts > 0", name=op.f("ck_auth_rate_limits_positive_attempts")),
        sa.PrimaryKeyConstraint("key", name="pk_auth_rate_limits"),
    )
    op.create_index("ix_auth_rate_limits_window_started_at", "auth_rate_limits", ["window_started_at"])


def downgrade() -> None:
    op.drop_index("ix_auth_rate_limits_window_started_at", table_name="auth_rate_limits")
    op.drop_table("auth_rate_limits")
