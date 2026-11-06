"""Real PostgreSQL acceptance tests. Never start a service implicitly."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from icalendar import Calendar
from sqlalchemy import func, select, update
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash

from app import create_app
from pycin.pycin import Query
from pycinwa.auth import check_auth_limit
from pycinwa.database import Cinema, Movie, Screening, User, WatchlistItem, transaction
from pycinwa.database.catalog import get_screenings, store_events
from pycinwa.database.models import AuthRateLimit
from pycinwa.models import models
from tests.test_database import database, migrated_database

__all__ = ["database", "migrated_database"]
PASSWORD = "synthetic-web-test-password"


@pytest.fixture
def live_web(migrated_database):
    app = create_app({
        "TESTING": True, "SECRET_KEY": "synthetic-shared-test-secret-not-real",
        "DATABASE_URL": migrated_database.url,
        "SESSION_COOKIE_SECURE": False,
    })
    cinema = models.Cinema("1126", "Test Cinema")
    event = models.Event(
        "0001", "https://example.invalid/booking",
        models.Movie("0002", "Test Movie", 90, None, None, []),
        datetime(2026, 11, 7, 18), cinema, False, [],
    )
    with app.app_context():
        store_events(cinema, date(2026, 11, 7), [event])
    with transaction(migrated_database) as db:
        screening_id = db.scalar(select(Screening.id))
    yield app, app.test_client(), migrated_database, cinema, event, screening_id
    app.extensions["database"].dispose()


def register(client, username, post_form):
    client.get("/auth/register")
    return post_form(client, "/auth/register", {
        "username": username, "password": PASSWORD, "confirmation": PASSWORD,
    })


def test_f1_search_and_movies_read_persisted_internal_screening_id(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    assert register(client, "TestUser", post_form).status_code == 302
    with patch("pycinwa.database.catalog.CINEMAS", [cinema]), \
            patch("pycinwa.database.catalog.fetch_events") as fetch:
        response = client.get("/main/?date=2026-11-07&title=test&max_length=90&cinemas=1126")
        assert response.status_code == 200
        assert b"Test Movie" in response.data
        assert f"/main/api/add-to-watchlist/{screening_id}".encode() in response.data
        assert b"Test Movie" not in client.get("/main/?date=2026-11-07&title=absent").data
        with patch("pycinwa.movies.route.datetime") as clock:
            clock.now.return_value = datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
            assert client.get("/movies/").status_code == 200
        fetch.assert_not_called()
    with client.session_transaction() as state:
        assert not {"fetched", "watchlist", "UPLOAD_FOLDER"} & set(state)


def test_f2_f3_persistent_watchlist_invalid_id_correction_and_export(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    assert register(client, "TestUser", post_form).status_code == 302
    path = f"/main/api/add-to-watchlist/{screening_id}"
    for _ in range(2):
        assert post_form(client, path).status_code == 302
    assert post_form(client, "/main/api/add-to-watchlist/999999").status_code == 404
    with transaction(engine) as db:
        assert db.scalar(select(func.count()).select_from(WatchlistItem)) == 1
    app.extensions["database"].dispose()
    assert b"Test Movie" in client.get("/watchlist/").data
    response = post_form(client, "/watchlist/export")
    events = Calendar.from_ical(response.data).walk("VEVENT")
    assert len(events) == 1
    assert events[0].decoded("DTSTART") == datetime(2026, 11, 7, 17, tzinfo=timezone.utc)
    assert post_form(client, f"/main/api/remove-from-watchlist/{screening_id}").status_code == 302
    assert post_form(client, path).status_code == 302


def test_f5_invalid_duplicate_registration_login_and_new_client(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    client.get("/auth/register")
    assert post_form(client, "/auth/register", {"username": "ab"}).status_code == 400
    assert register(client, "TestUser", post_form).status_code == 302
    post_form(client, f"/main/api/add-to-watchlist/{screening_id}")
    post_form(client, "/auth/logout")
    assert client.get("/watchlist/").status_code == 302
    fresh = app.test_client()
    assert register(fresh, "testuser", post_form).status_code == 400
    with transaction(engine) as db:
        users = list(db.scalars(select(User)))
        assert len(users) == 1
        assert check_password_hash(users[0].password_hash, PASSWORD)
    fresh.get("/auth/login")
    assert post_form(fresh, "/auth/login", {"username": "TESTUSER", "password": "wrong-password"}).status_code == 401
    assert post_form(fresh, "/auth/login", {"username": "TESTUSER", "password": PASSWORD}).status_code == 302
    assert b"Test Movie" in fresh.get("/watchlist/").data


def test_real_user_isolation_for_read_remove_reset_and_export(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    second = app.test_client()
    register(client, "FirstUser", post_form)
    register(second, "SecondUser", post_form)
    post_form(client, f"/main/api/add-to-watchlist/{screening_id}")
    assert b"Test Movie" not in second.get("/watchlist/").data
    assert post_form(second, f"/main/api/remove-from-watchlist/{screening_id}").status_code == 404
    post_form(second, "/watchlist/reset")
    assert Calendar.from_ical(post_form(second, "/watchlist/export").data).walk("VEVENT") == []
    assert b"Test Movie" in client.get("/watchlist/").data


def test_shared_key_survives_new_app_and_key_rotation_only_requires_login(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    register(client, "TestUser", post_form)
    post_form(client, f"/main/api/add-to-watchlist/{screening_id}")
    cookie = client.get_cookie("session").value
    for secret, expected in ((app.secret_key, 200), ("synthetic-rotated-key-at-least-32-chars", 302)):
        other = create_app({
            "TESTING": True, "SECRET_KEY": secret, "DATABASE_URL": engine.url,
            "SESSION_COOKIE_SECURE": False,
        })
        try:
            new_client = other.test_client()
            new_client.set_cookie("session", cookie)
            assert new_client.get("/watchlist/").status_code == expected
        finally:
            other.extensions["database"].dispose()
    with transaction(engine) as db:
        assert db.scalar(select(func.count()).select_from(WatchlistItem)) == 1


def test_expired_auth_rate_window_resets_and_concurrent_attempts_are_atomic(live_web):
    app, client, engine, cinema, event, screening_id = live_web

    def attempt():
        with app.test_request_context("/auth/login", environ_base={"REMOTE_ADDR": "127.0.0.1"}):
            try:
                check_auth_limit()
            except HTTPException as exc:
                return exc.response.status_code
            return 200

    with ThreadPoolExecutor(max_workers=4) as executor:
        statuses = list(executor.map(lambda _: attempt(), range(12)))
    assert statuses.count(200) == 10
    assert statuses.count(429) == 2
    with transaction(engine) as db:
        db.execute(update(AuthRateLimit).values(
            window_started_at=datetime.now(timezone.utc) - timedelta(minutes=16),
        ))
    assert attempt() == 200
    with transaction(engine) as db:
        assert db.scalar(select(AuthRateLimit.attempts)) == 1


def test_empty_refresh_preserves_saved_screenings_and_empty_fetch_state(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    register(client, "TestUser", post_form)
    post_form(client, f"/main/api/add-to-watchlist/{screening_id}")
    with app.app_context():
        store_events(cinema, date(2026, 11, 7), [])
        with patch("pycinwa.database.catalog.CINEMAS", [cinema]), \
                patch("pycinwa.database.catalog.fetch_events") as fetch:
            assert get_screenings(date(2026, 11, 7)) == []
            fetch.assert_not_called()
    with transaction(engine) as db:
        assert db.get(Screening, screening_id).is_current is False
    assert b"Test Movie" in client.get("/watchlist/").data


def test_bad_refresh_rolls_back_without_changing_saved_data(live_web):
    app, client, engine, cinema, event, screening_id = live_web
    event.date = datetime(2026, 11, 8, 18)
    with app.app_context(), pytest.raises(ValueError, match="another local date"):
        store_events(cinema, date(2026, 11, 7), [event])
    with transaction(engine) as db:
        assert db.get(Screening, screening_id).is_current
        assert db.scalar(select(func.count()).select_from(Movie)) == 1
        assert db.scalar(select(func.count()).select_from(Cinema)) == 1
    with app.app_context(), patch("pycinwa.database.catalog.CINEMAS", [cinema]), \
            patch("pycinwa.database.catalog.fetch_events", return_value=Query([])):
        assert len(get_screenings(date(2026, 11, 7))) == 1
