"""Add the persistent external API refresh queue."""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "refresh_jobs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("cinema_id", sa.Text(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_token", sa.String(36), nullable=True),
        sa.Column("last_error", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name=op.f("ck_refresh_jobs_valid_status"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_refresh_jobs_nonnegative_attempts")),
        sa.PrimaryKeyConstraint("id", name="pk_refresh_jobs"),
        sa.UniqueConstraint("cinema_id", "local_date", name="uq_refresh_jobs_cinema_id"),
    )
    op.create_index(
        "ix_refresh_jobs_status_available_at",
        "refresh_jobs", ["status", "available_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_refresh_jobs_status_available_at", table_name="refresh_jobs")
    op.drop_table("refresh_jobs")
