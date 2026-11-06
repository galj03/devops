"""Create the P2 relational schema."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("username_normalized", sa.String(64), nullable=False),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("username ~ '^[A-Za-z0-9_.-]{3,64}$'", name=op.f("ck_users_username_format")),
        sa.CheckConstraint("username_normalized = lower(username)", name=op.f("ck_users_username_normalized")),
        sa.CheckConstraint("length(password_hash) > 0", name=op.f("ck_users_password_hash_nonempty")),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("username_normalized", name="uq_users_username_normalized"),
    )
    op.create_table(
        "cinemas",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.CheckConstraint("length(id) > 0", name=op.f("ck_cinemas_id_nonempty")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_cinemas_name_nonempty")),
        sa.PrimaryKeyConstraint("id", name="pk_cinemas"),
    )
    op.create_table(
        "movies",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("length_minutes", sa.Integer(), nullable=False),
        sa.Column("video_link", sa.Text(), nullable=True),
        sa.Column("poster_link", sa.Text(), nullable=True),
        sa.Column("attributes", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.CheckConstraint("length(id) > 0", name=op.f("ck_movies_id_nonempty")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_movies_name_nonempty")),
        sa.CheckConstraint("length_minutes > 0", name=op.f("ck_movies_positive_length")),
        sa.CheckConstraint("jsonb_typeof(attributes) = 'array'", name=op.f("ck_movies_attributes_array")),
        sa.PrimaryKeyConstraint("id", name="pk_movies"),
    )
    op.create_table(
        "screenings",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("cinema_id", sa.Text(), nullable=False),
        sa.Column("movie_id", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("booking_link", sa.Text(), nullable=False),
        sa.Column("sold_out", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("attributes", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("is_current", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.CheckConstraint("length(external_id) > 0", name=op.f("ck_screenings_external_id_nonempty")),
        sa.CheckConstraint("jsonb_typeof(attributes) = 'array'", name=op.f("ck_screenings_attributes_array")),
        sa.ForeignKeyConstraint(["cinema_id"], ["cinemas.id"], name="fk_screenings_cinema_id_cinemas", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["movie_id"], ["movies.id"], name="fk_screenings_movie_id_movies", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_screenings"),
        sa.UniqueConstraint("cinema_id", "external_id", name="uq_screenings_cinema_id"),
    )
    op.create_index("ix_screenings_cinema_id_starts_at", "screenings", ["cinema_id", "starts_at"])
    op.create_index("ix_screenings_movie_id", "screenings", ["movie_id"])
    op.create_table(
        "watchlist_items",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("screening_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_watchlist_items_user_id_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["screening_id"], ["screenings.id"], name="fk_watchlist_items_screening_id_screenings", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("user_id", "screening_id", name="pk_watchlist_items"),
    )
    op.create_index("ix_watchlist_items_screening_id", "watchlist_items", ["screening_id"])
    op.create_table(
        "fetch_state",
        sa.Column("cinema_id", sa.Text(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=False),
        sa.CheckConstraint("result_count >= 0", name=op.f("ck_fetch_state_nonnegative_result_count")),
        sa.ForeignKeyConstraint(["cinema_id"], ["cinemas.id"], name="fk_fetch_state_cinema_id_cinemas", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("cinema_id", "local_date", name="pk_fetch_state"),
    )


def downgrade() -> None:
    op.drop_table("fetch_state")
    op.drop_index("ix_watchlist_items_screening_id", table_name="watchlist_items")
    op.drop_table("watchlist_items")
    op.drop_index("ix_screenings_movie_id", table_name="screenings")
    op.drop_index("ix_screenings_cinema_id_starts_at", table_name="screenings")
    op.drop_table("screenings")
    op.drop_table("movies")
    op.drop_table("cinemas")
    op.drop_table("users")
