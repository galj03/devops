from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey,
    Identity, Index, Integer, MetaData, String, Text, UniqueConstraint,
    false, func, true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator[datetime]):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(
        self, value: datetime | None, dialect: Dialect,
    ) -> datetime | None:
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("Database timestamps must be timezone-aware.")
        return value.astimezone(timezone.utc)

    def process_result_value(
        self, value: datetime | None, dialect: Dialect,
    ) -> datetime | None:
        return None if value is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "ix": "ix_%(table_name)s_%(column_0_name)s",
    })


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username_normalized"),
        CheckConstraint(
            "username ~ '^[A-Za-z0-9_.-]{3,64}$'", name="username_format",
        ),
        CheckConstraint(
            "username_normalized = lower(username)", name="username_normalized",
        ),
        CheckConstraint("length(password_hash) > 0", name="password_hash_nonempty"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    username: Mapped[str] = mapped_column(String(64))
    username_normalized: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(),
    )
    watchlist_items: Mapped[list["WatchlistItem"]] = relationship(
        back_populates="user", passive_deletes="all",
    )


class AuthRateLimit(Base):
    __tablename__ = "auth_rate_limits"
    __table_args__ = (
        CheckConstraint("attempts > 0", name="positive_attempts"),
        Index("ix_auth_rate_limits_window_started_at", "window_started_at"),
    )

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    attempts: Mapped[int] = mapped_column(Integer)


class Cinema(Base):
    __tablename__ = "cinemas"
    __table_args__ = (
        CheckConstraint("length(id) > 0", name="id_nonempty"),
        CheckConstraint("length(trim(name)) > 0", name="name_nonempty"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    screenings: Mapped[list["Screening"]] = relationship(
        back_populates="cinema", passive_deletes="all",
    )
    fetch_states: Mapped[list["FetchState"]] = relationship(
        back_populates="cinema", passive_deletes="all",
    )


class Movie(Base):
    __tablename__ = "movies"
    __table_args__ = (
        CheckConstraint("length(id) > 0", name="id_nonempty"),
        CheckConstraint("length(trim(name)) > 0", name="name_nonempty"),
        CheckConstraint("length_minutes > 0", name="positive_length"),
        CheckConstraint("jsonb_typeof(attributes) = 'array'", name="attributes_array"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    length_minutes: Mapped[int] = mapped_column(Integer)
    video_link: Mapped[str | None] = mapped_column(Text)
    poster_link: Mapped[str | None] = mapped_column(Text)
    attributes: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default="[]",
    )
    screenings: Mapped[list["Screening"]] = relationship(
        back_populates="movie", passive_deletes="all",
    )


class Screening(Base):
    __tablename__ = "screenings"
    __table_args__ = (
        UniqueConstraint("cinema_id", "external_id"),
        CheckConstraint("length(external_id) > 0", name="external_id_nonempty"),
        CheckConstraint("jsonb_typeof(attributes) = 'array'", name="attributes_array"),
        Index("ix_screenings_cinema_id_starts_at", "cinema_id", "starts_at"),
        Index("ix_screenings_movie_id", "movie_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    external_id: Mapped[str] = mapped_column(Text)
    cinema_id: Mapped[str] = mapped_column(
        ForeignKey("cinemas.id", ondelete="RESTRICT"),
    )
    movie_id: Mapped[str] = mapped_column(
        ForeignKey("movies.id", ondelete="RESTRICT"),
    )
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime())
    booking_link: Mapped[str] = mapped_column(Text)
    sold_out: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    attributes: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default="[]",
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(),
    )
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    cinema: Mapped[Cinema] = relationship(back_populates="screenings")
    movie: Mapped[Movie] = relationship(back_populates="screenings")
    watchlist_items: Mapped[list["WatchlistItem"]] = relationship(
        back_populates="screening", passive_deletes="all",
    )


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    __table_args__ = (Index("ix_watchlist_items_screening_id", "screening_id"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True,
    )
    screening_id: Mapped[int] = mapped_column(
        ForeignKey("screenings.id", ondelete="RESTRICT"), primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(),
    )
    user: Mapped[User] = relationship(back_populates="watchlist_items")
    screening: Mapped[Screening] = relationship(back_populates="watchlist_items")


class FetchState(Base):
    __tablename__ = "fetch_state"
    __table_args__ = (
        CheckConstraint("result_count >= 0", name="nonnegative_result_count"),
    )

    cinema_id: Mapped[str] = mapped_column(
        ForeignKey("cinemas.id", ondelete="RESTRICT"), primary_key=True,
    )
    local_date: Mapped[date] = mapped_column(Date, primary_key=True)
    last_success_at: Mapped[datetime] = mapped_column(UTCDateTime())
    result_count: Mapped[int] = mapped_column(Integer)
    cinema: Mapped[Cinema] = relationship(back_populates="fetch_states")


class RefreshJob(Base):
    __tablename__ = "refresh_jobs"
    __table_args__ = (
        UniqueConstraint("cinema_id", "local_date"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="valid_status",
        ),
        CheckConstraint("attempts >= 0", name="nonnegative_attempts"),
        Index("ix_refresh_jobs_status_available_at", "status", "available_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    cinema_id: Mapped[str] = mapped_column(Text)
    local_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    lease_token: Mapped[str | None] = mapped_column(String(36))
    last_error: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
