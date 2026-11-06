import os
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, inspect, select, text, update
from sqlalchemy.exc import DataError, IntegrityError, StatementError
from werkzeug.security import check_password_hash, generate_password_hash

from pycinwa.database import (
    Base, Cinema, FetchState, Movie, Screening, User, WatchlistItem,
    create_database_engine, transaction,
)


@pytest.fixture
def database():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Real PostgreSQL required; set TEST_DATABASE_URL for a disposable database.")
    admin = create_database_engine(url)
    name = "pycinwa_test_" + uuid4().hex
    engine = None
    try:
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        engine = create_database_engine(admin.url.set(database=name))
        yield engine
    finally:
        if engine is not None:
            engine.dispose()
            with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
                connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def migrate(engine: Engine, operation: str = "upgrade", revision: str = "head") -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        if operation == "check":
            command.check(config)
        elif operation == "downgrade":
            command.downgrade(config, revision)
        else:
            command.upgrade(config, revision)


@pytest.fixture
def migrated_database(database):
    migrate(database)
    return database


def seed(engine: Engine) -> tuple[int, int]:
    with transaction(engine) as session:
        user = User(
            username="TestUser", username_normalized="testuser",
            password_hash=generate_password_hash("synthetic-test-password"),
        )
        screening = Screening(
            external_id="0001",
            cinema=Cinema(id="001", name="Test Cinema"),
            movie=Movie(id="002", name="Test Movie", length_minutes=90),
            starts_at=datetime(2026, 11, 7, 18, tzinfo=ZoneInfo("Europe/Budapest")),
            booking_link="https://example.invalid/booking",
        )
        session.add_all([user, screening])
        session.flush()
        session.add(WatchlistItem(user=user, screening=screening))
        return user.id, screening.id


def test_migration_is_repeatable_reversible_and_matches_model(database):
    migrate(database)
    migrate(database)
    assert set(inspect(database).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
    migrate(database, "check")
    with database.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0002"
    screening_indexes = {index["name"] for index in inspect(database).get_indexes("screenings")}
    assert {"ix_screenings_movie_id", "ix_screenings_cinema_id_starts_at"} <= screening_indexes
    assert inspect(database).get_indexes("watchlist_items")[0]["name"] == "ix_watchlist_items_screening_id"
    migrate(database, "downgrade", "base")
    assert set(inspect(database).get_table_names()) == {"alembic_version"}
    migrate(database)
    migrate(database, "check")


def test_relationships_hash_json_and_utc_survive_new_connection(migrated_database):
    user_id, screening_id = seed(migrated_database)
    with transaction(migrated_database) as session:
        session.add(FetchState(
            cinema_id="001", local_date=date(2026, 11, 7),
            last_success_at=datetime(2026, 11, 6, 12, tzinfo=timezone.utc),
            result_count=1,
        ))
    migrated_database.dispose()
    fresh_engine = create_database_engine(migrated_database.url)
    try:
        with transaction(fresh_engine) as session:
            user = session.get(User, user_id)
            assert user is not None
            assert check_password_hash(user.password_hash, "synthetic-test-password")
            assert user.password_hash != "synthetic-test-password"
            item = user.watchlist_items[0]
            assert item.screening_id == screening_id
            assert item.screening.movie.id == "002"
            assert item.screening.cinema.id == "001"
            assert item.screening.movie.attributes == []
            assert item.screening.attributes == []
            assert item.screening.is_current and not item.screening.sold_out
            assert item.screening.starts_at == datetime(2026, 11, 7, 17, tzinfo=timezone.utc)
            assert user.created_at.utcoffset().total_seconds() == 0
            assert session.get(FetchState, ("001", date(2026, 11, 7))).result_count == 1
    finally:
        fresh_engine.dispose()


def test_username_normalization_and_uniqueness_are_database_constraints(migrated_database):
    seed(migrated_database)
    for username, normalized, error in (
        ("testuser", "testuser", IntegrityError),
        ("OtherUser", "wrong", IntegrityError),
        ("ab", "ab", IntegrityError),
        ("a" * 65, "a" * 65, DataError),
        ("invalid name", "invalid name", IntegrityError),
    ):
        with pytest.raises(error):
            with transaction(migrated_database) as session:
                session.add(User(
                    username=username, username_normalized=normalized,
                    password_hash=generate_password_hash("synthetic-test-password"),
                ))
    with transaction(migrated_database) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_screening_identity_is_scoped_to_cinema_and_length_is_positive(migrated_database):
    seed(migrated_database)
    with transaction(migrated_database) as session:
        session.add(Screening(
            external_id="0001", cinema=Cinema(id="003", name="Other Cinema"),
            movie_id="002", starts_at=datetime.now(timezone.utc),
            booking_link="https://example.invalid/other",
        ))
    with pytest.raises(IntegrityError):
        with transaction(migrated_database) as session:
            session.add(Screening(
                external_id="0001", cinema_id="001", movie_id="002",
                starts_at=datetime.now(timezone.utc), booking_link="",
            ))
    for length in (0, -1):
        with pytest.raises(IntegrityError):
            with transaction(migrated_database) as session:
                session.add(Movie(id="invalid", name="Invalid Movie", length_minutes=length))
    with transaction(migrated_database) as session:
        assert session.scalar(select(func.count()).select_from(Screening)) == 2


def test_watchlist_is_unique_per_user_and_rejects_missing_references(migrated_database):
    user_id, screening_id = seed(migrated_database)
    with pytest.raises(IntegrityError):
        with transaction(migrated_database) as session:
            session.add(WatchlistItem(user_id=user_id, screening_id=screening_id))
    for owner, screening in ((user_id, -1), (-1, screening_id)):
        with pytest.raises(IntegrityError):
            with transaction(migrated_database) as session:
                session.add(WatchlistItem(user_id=owner, screening_id=screening))
    with transaction(migrated_database) as session:
        other = User(
            username="OtherUser", username_normalized="otheruser",
            password_hash=generate_password_hash("synthetic-test-password"),
        )
        session.add(other)
        session.flush()
        assert session.scalars(select(WatchlistItem).where(WatchlistItem.user_id == other.id)).all() == []
        session.add(WatchlistItem(user=other, screening_id=screening_id))
    with transaction(migrated_database) as session:
        assert len(session.scalars(select(WatchlistItem).where(WatchlistItem.user_id == user_id)).all()) == 1
        assert session.scalar(select(func.count()).select_from(WatchlistItem)) == 2


def test_saved_screening_cannot_be_deleted_and_can_be_marked_old(migrated_database):
    user_id, screening_id = seed(migrated_database)
    with pytest.raises(IntegrityError):
        with transaction(migrated_database) as session:
            session.delete(session.get(Screening, screening_id))
    with transaction(migrated_database) as session:
        screening = session.get(Screening, screening_id)
        screening.is_current = False
    with transaction(migrated_database) as session:
        item = session.get(WatchlistItem, (user_id, screening_id))
        assert item is not None and not item.screening.is_current


def test_empty_fetch_state_is_persisted_and_count_cannot_be_negative(migrated_database):
    seed(migrated_database)
    timestamp = datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
    with transaction(migrated_database) as session:
        session.add(FetchState(
            cinema_id="001", local_date=date(2026, 11, 8),
            last_success_at=timestamp, result_count=0,
        ))
    for count in (1, -1):
        with pytest.raises(IntegrityError):
            with transaction(migrated_database) as session:
                session.add(FetchState(
                    cinema_id="001",
                    local_date=date(2026, 11, 8 if count == 1 else 9),
                    last_success_at=timestamp, result_count=count,
                ))
    with transaction(migrated_database) as session:
        state = session.get(FetchState, ("001", date(2026, 11, 8)))
        assert state is not None and state.result_count == 0
        assert state.last_success_at == timestamp
        assert session.get(FetchState, ("001", date(2026, 11, 9))) is None


def test_transactions_roll_back_invalid_json_naive_time_and_partial_writes(migrated_database):
    user_id, screening_id = seed(migrated_database)
    with pytest.raises(RuntimeError, match="controlled failure"):
        with transaction(migrated_database) as session:
            session.get(Screening, screening_id).is_current = False
            session.add(FetchState(
                cinema_id="001", local_date=date(2026, 11, 7),
                last_success_at=datetime.now(timezone.utc), result_count=0,
            ))
            session.flush()
            raise RuntimeError("controlled failure")
    with pytest.raises(IntegrityError):
        with transaction(migrated_database) as session:
            session.execute(
                update(Movie).where(Movie.id == "002").values(
                    attributes={"invalid": "not an array"},
                ),
            )
    with pytest.raises(StatementError, match="timezone-aware"):
        with transaction(migrated_database) as session:
            session.get(Screening, screening_id).starts_at = datetime(2026, 11, 7, 18)
    with transaction(migrated_database) as session:
        assert session.get(Screening, screening_id).is_current
        assert session.get(Movie, "002").attributes == []
        assert session.get(FetchState, ("001", date(2026, 11, 7))) is None
        assert session.get(WatchlistItem, (user_id, screening_id)) is not None
