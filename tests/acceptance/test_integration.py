from datetime import date, datetime, timedelta, timezone
from threading import Thread

import pytest
import requests
from icalendar import Calendar
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash

from pycinwa.database import FetchState, RefreshJob, Screening, User, WatchlistItem, transaction
from tests.acceptance.api_stub import make_server
from tests.test_database import database, migrate, migrated_database, seed
from tests.test_web_database import PASSWORD, live_web, register
from pycinwa.worker import process_one_job

__all__ = ["database", "migrated_database", "live_web"]
pytestmark = pytest.mark.integration


@pytest.fixture
def local_api(live_web, monkeypatch):
    app = live_web[0]
    server = make_server()
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    app.config.update(CINEMA_API_BASE_URL=url, CINEMA_API_READ_TIMEOUT=0.05)
    monkeypatch.setenv("CINEMA_API_BASE_URL", url)
    monkeypatch.setenv("CINEMA_API_READ_TIMEOUT", "0.05")
    monkeypatch.setenv("CINEMA_API_CONNECT_TIMEOUT", "0.5")
    try:
        assert requests.get(url + "/health", timeout=2).status_code == 200
        yield url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_i1_clean_and_previous_schema_upgrade(database):
    migrate(database, revision="0001")
    user_id, screening_id = seed(database)
    migrate(database)
    migrate(database)
    migrate(database, "check")
    with transaction(database) as db:
        assert db.get(User, user_id).watchlist_items[0].screening_id == screening_id
    migrate(database, "downgrade", "base")
    migrate(database)
    migrate(database, "check")


def test_i2_real_http_validation_and_idempotent_storage(live_web, local_api):
    app, client, engine, *rest = live_web
    for _ in range(2):
        response = client.get("/main/?date=2026-11-08&cinemas=1124")
        assert response.status_code == 200
        assert process_one_job(engine)
        response = client.get("/main/?date=2026-11-08&cinemas=1124")
        assert response.status_code == 200 and b"P5 Short Movie" in response.data
        with transaction(engine) as db:
            db.execute(update(FetchState).values(last_success_at=datetime.now(timezone.utc) - timedelta(hours=1)))
    with transaction(engine) as db:
        assert db.scalar(select(func.count()).select_from(Screening).where(Screening.cinema_id == "1124")) == 2
        assert db.get(FetchState, ("1124", date(2026, 11, 8))).result_count == 2


def test_i3_real_http_timeout_invalid_data_preserve_cache(live_web, local_api):
    app, client, engine, *rest = live_web
    path = "/main/?date=2026-11-08&cinemas=1124"
    assert client.get(path).status_code == 200
    assert process_one_job(engine)
    with transaction(engine) as db:
        db.execute(update(FetchState).values(last_success_at=datetime.now(timezone.utc) - timedelta(hours=1)))
    requests.post(local_api + "/control", json={"mode": "error"}, timeout=2).raise_for_status()
    response = client.get(path)
    assert response.status_code == 200
    assert process_one_job(engine)
    response = client.get(path)
    assert response.status_code == 200
    assert b"Showing saved data while the programme refreshes" in response.data
    assert b"P5 Short Movie" in response.data
    with transaction(engine) as db:
        job = db.scalar(select(RefreshJob).where(RefreshJob.cinema_id == "1124"))
        assert job.status == "queued" and job.attempts == 1
        assert db.scalar(select(FetchState.result_count).where(FetchState.cinema_id == "1124")) == 2
    requests.post(local_api + "/control", json={"mode": "success"}, timeout=2).raise_for_status()
    with transaction(engine) as db:
        db.execute(update(RefreshJob).where(RefreshJob.cinema_id == "1124").values(
            available_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        ))
    assert process_one_job(engine)
    assert b"Showing saved data" not in client.get(path).data


def test_i4_watchlist_crud_is_persistent_and_idempotent(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    register(client, "TestUser", post_form)
    path = f"/main/api/add-to-watchlist/{screening_id}"
    for _ in range(2):
        assert post_form(client, path).status_code == 302
    with transaction(engine) as db:
        assert db.scalar(select(func.count()).select_from(WatchlistItem)) == 1
    assert b"Test Movie" in client.get("/watchlist/").data
    assert post_form(client, f"/main/api/remove-from-watchlist/{screening_id}").status_code == 302
    assert b"Test Movie" not in client.get("/watchlist/").data
    post_form(client, path)
    assert post_form(client, "/watchlist/reset").status_code == 302
    assert b"Test Movie" not in client.get("/watchlist/").data


def test_i5_two_users_and_anonymous_access(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    other = app.test_client()
    register(client, "FirstUser", post_form)
    register(other, "SecondUser", post_form)
    post_form(client, f"/main/api/add-to-watchlist/{screening_id}")
    assert b"Test Movie" not in other.get("/watchlist/").data
    assert post_form(other, f"/main/api/remove-from-watchlist/{screening_id}").status_code == 404
    post_form(other, "/watchlist/reset")
    assert Calendar.from_ical(post_form(other, "/watchlist/export").data).walk("VEVENT") == []
    assert b"Test Movie" in client.get("/watchlist/").data
    anonymous = app.test_client()
    assert anonymous.get("/watchlist/").status_code == 302
    assert anonymous.post(f"/main/api/add-to-watchlist/{screening_id}").status_code == 401
    assert anonymous.post("/watchlist/export").status_code == 302


def test_i6_http_calendar_content_and_empty_list(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    register(client, "TestUser", post_form)
    assert Calendar.from_ical(post_form(client, "/watchlist/export").data).walk("VEVENT") == []
    post_form(client, f"/main/api/add-to-watchlist/{screening_id}")
    response = post_form(client, "/watchlist/export")
    assert response.status_code == 200 and response.mimetype == "text/calendar"
    assert response.headers["Cache-Control"] == "private, no-store"
    entries = Calendar.from_ical(response.data).walk("VEVENT")
    assert len(entries) == 1
    entry = entries[0]
    assert str(entry["SUMMARY"]) == "Test Movie"
    assert str(entry["UID"]) == f"screening-{screening_id}@pycinwa"
    assert entry.decoded("DTSTART") == datetime(2026, 11, 7, 17, tzinfo=timezone.utc)
    assert entry.decoded("DTEND") == datetime(2026, 11, 7, 18, 30, tzinfo=timezone.utc)


def test_i7_reconnection_and_atomic_rollback(migrated_database):
    engine = migrated_database
    user_id, screening_id = seed(engine)
    engine.dispose()
    with transaction(engine) as db:
        assert db.get(User, user_id).watchlist_items[0].screening_id == screening_id
    with pytest.raises(IntegrityError):
        with transaction(engine) as db:
            db.add(User(username="RollbackUser", username_normalized="rollbackuser", password_hash="synthetic"))
            db.flush()
            db.add(WatchlistItem(user_id=user_id, screening_id=999999))
    with transaction(engine) as db:
        assert db.scalar(select(User).where(User.username_normalized == "rollbackuser")) is None
        assert db.scalar(select(func.count()).select_from(WatchlistItem)) == 1


def test_i8_registration_session_csrf_and_shared_throttle(live_web, post_form):
    app, client, engine, cinema, event, screening_id = live_web
    client.get("/auth/register")
    assert client.post("/auth/register", data={"username": "TestUser"}).status_code == 400
    assert post_form(client, "/auth/register", {"username": "ab"}).status_code == 400
    with client.session_transaction() as state:
        state["fetched"] = ["obsolete"]
        old_token = state["csrf_token"]
    assert register(client, "TestUser", post_form).status_code == 302
    with client.session_transaction() as state:
        assert "fetched" not in state and state["csrf_token"] != old_token
    assert client.post("/watchlist/reset", data={"csrf_token": "wrong"}).status_code == 400
    assert post_form(client, "/auth/logout").status_code == 302
    assert client.get("/watchlist/").status_code == 302
    other = app.test_client()
    assert register(other, "testuser", post_form).status_code == 400
    with transaction(engine) as db:
        users = list(db.scalars(select(User)))
        assert len(users) == 1 and check_password_hash(users[0].password_hash, PASSWORD)
    other.get("/auth/login")
    statuses = [post_form(other, "/auth/login", {"username": "missing", "password": "wrong"}).status_code for _ in range(12)]
    assert 429 in statuses and statuses[-1] == 429
