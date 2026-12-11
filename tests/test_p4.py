from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from icalendar import Calendar
from sqlalchemy.exc import OperationalError

from pycinwa.database.catalog import as_event, store_events
from pycinwa.watchlist.controller import WatchlistController


@pytest.fixture
def cached_catalog(web, monkeypatch):
    app, client, store = web
    screening = store.screenings[1]
    db = Mock()
    db.get.return_value = SimpleNamespace(
        last_success_at=datetime(2026, 11, 6, 12, tzinfo=timezone.utc), result_count=1,
    )
    db.scalars.return_value = [screening]

    @contextmanager
    def mocked_transaction(engine):
        yield db

    monkeypatch.setattr("pycinwa.database.catalog.transaction", mocked_transaction)
    monkeypatch.setattr("pycinwa.database.catalog.CINEMAS", [as_event(screening).cinema])
    monkeypatch.setattr("pycinwa.database.catalog._refresh_snapshot", lambda day, cinemas, enqueue: {
        "date": day.isoformat(), "cinema_id": str(cinemas[0].id), "entries": [{
            "cinema": "Baseline Cinema", "status": "queued",
            "last_success": "2026-11-06T13:00:00+01:00",
        }], "pending": True, "failed": False, "stale": True,
        "last_success": "2026-11-06T13:00:00+01:00",
    })
    return app, client, store, db


@pytest.mark.parametrize("page", ["/main/?date=2026-11-07", "/movies/"])
def test_stale_cache_is_served_while_worker_refreshes_on_both_pages(cached_catalog, page):
    app, client, store, db = cached_catalog
    with patch("pycin.api.requests.get") as get, \
            patch("pycinwa.database.catalog.store_events") as persist:
        response = client.get(page)
    assert response.status_code == 200
    assert b"Baseline Movie" in response.data
    assert b"Showing saved data while the programme refreshes" in response.data
    persist.assert_not_called()
    get.assert_not_called()


def test_stale_empty_success_is_not_confused_with_no_previous_fetch(cached_catalog):
    app, client, store, db = cached_catalog
    db.get.return_value.result_count = 0
    db.scalars.return_value = []
    response = client.get("/main/?date=2026-11-07")
    assert response.status_code == 200
    assert b"Showing saved data while the programme refreshes" in response.data
    assert b"Programme data is not available yet" in response.data


@pytest.mark.parametrize("page", ["/main/?date=2026-11-07", "/movies/"])
def test_no_previous_fetch_shows_loading_and_saved_list_remains_usable(cached_catalog, sign_in, post_form, page):
    app, client, store, db = cached_catalog
    sign_in(client)
    post_form(client, "/main/api/add-to-watchlist/1")
    with patch("pycin.api.requests.get") as get:
        app_state = {
            "date": "2026-11-07", "cinema_id": "1126", "entries": [{
                "cinema": "Baseline Cinema", "status": "queued", "last_success": None,
            }], "pending": True, "failed": False, "stale": False, "last_success": None,
        }
        with patch("pycinwa.database.catalog._refresh_snapshot", return_value=app_state):
            response = client.get(page)
        assert response.status_code == 200
        assert b"Programme data is loading" in response.data
        assert b"Baseline Movie" in client.get("/watchlist/").data
        events = Calendar.from_ical(post_form(client, "/watchlist/export").data).walk("VEVENT")
        assert len(events) == 1
        get.assert_not_called()
    assert store.items == {(1, 1)}


def test_refresh_status_endpoint_reports_worker_progress(cached_catalog, monkeypatch):
    app, client, store, db = cached_catalog
    monkeypatch.setattr(
        "pycinwa.main.route.refresh_status",
        lambda day, cinema_id: {
            "pending": False, "failed": True, "stale": True, "entries": [],
            "date": day.isoformat(), "cinema_id": cinema_id or "",
            "last_success": "2026-11-06T13:00:00+01:00",
        },
    )
    response = client.get("/main/api/refresh-status?date=2026-11-07&cinemas=1126")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json["failed"] is True
    assert response.json["pending"] is False


def test_database_failure_is_503_not_api_fallback(cached_catalog):
    app, client, store, db = cached_catalog
    with patch(
        "pycinwa.database.catalog.transaction",
        side_effect=OperationalError("synthetic", {}, Exception("synthetic")),
    ) as transaction, patch("pycin.api.requests.get") as get:
        response = client.get("/main/?date=2026-11-07")
    assert response.status_code == 503
    assert b"Database unavailable" in response.data
    assert b"Showing saved data" not in response.data
    transaction.assert_called_once()
    get.assert_not_called()


@pytest.mark.parametrize("invalid", ["date", "length", "duplicate", "dst"])
def test_store_validates_before_any_database_write(web, invalid):
    app, client, store = web
    event = as_event(store.screenings[1])
    events = [event]
    if invalid == "date":
        event.date += timedelta(days=1)
    elif invalid == "length":
        event.movie.length = 0
    elif invalid == "duplicate":
        events.append(event)
    else:
        event.date = datetime(2026, 3, 29, 2, 30)
    with app.app_context(), patch("pycinwa.database.catalog.transaction") as transaction:
        with pytest.raises(ValueError):
            store_events(event.cinema, date(2026, 11, 7), events)
    transaction.assert_not_called()


@pytest.mark.parametrize("query", ["date=2026-1-7", "date=9999-12-31", "date=2026-02-30", "max_length=-1"])
def test_invalid_filters_do_not_start_a_refresh(web, query):
    app, client, store = web
    with patch("pycinwa.main.route.get_screenings") as fetch:
        assert client.get("/main/?" + query).status_code == 400
    fetch.assert_not_called()


def test_watchlist_marks_old_noncurrent_and_started_screenings(web, sign_in, post_form):
    app, client, store = web
    sign_in(client)
    screening = store.screenings[1]
    screening.starts_at = datetime(2020, 1, 7, 17, tzinfo=timezone.utc)
    screening.is_current = False
    post_form(client, "/main/api/add-to-watchlist/1")
    response = client.get("/watchlist/")
    assert b"No longer in the current programme" in response.data
    assert b"This screening has started" in response.data
    assert b"Saved programme data may be out of date" in response.data
    assert b"Last updated:" in response.data


@pytest.mark.parametrize("length", [0, -1, True, "90"])
def test_export_invalid_duration_is_an_explicit_422(web, sign_in, post_form, length):
    app, client, store = web
    sign_in(client)
    post_form(client, "/main/api/add-to-watchlist/1")
    store.screenings[1].movie.length_minutes = length
    response = post_form(client, "/watchlist/export")
    assert response.status_code == 422
    assert b"invalid duration" in response.data
    assert store.items == {(1, 1)}


@pytest.mark.parametrize("invalid_time", [
    datetime(2026, 3, 29, 2, 30),
    datetime(2026, 10, 25, 2, 30),
    datetime(9999, 12, 31, 23, 30, tzinfo=timezone.utc),
])
def test_export_invalid_time_is_422_and_preserves_list(web, sign_in, post_form, invalid_time):
    app, client, store = web
    sign_in(client)
    post_form(client, "/main/api/add-to-watchlist/1")
    event = as_event(store.screenings[1])
    event.date = invalid_time
    with patch.object(WatchlistController, "get_all", return_value=[event]):
        response = post_form(client, "/watchlist/export")
    assert response.status_code == 422
    assert b"invalid time" in response.data
    assert store.items == {(1, 1)}


def test_parallel_exports_have_private_independent_buffers(web, sign_in, post_form):
    app, client, store = web
    second = app.test_client()
    sign_in(client, 1)
    sign_in(second, 2)
    post_form(client, "/main/api/add-to-watchlist/1")
    barrier = Barrier(2)
    original = WatchlistController.get_all

    def synchronized_read(controller):
        events = original(controller)
        barrier.wait(timeout=5)
        return events

    with patch("pycinwa.watchlist.controller.WatchlistController.get_all", synchronized_read), \
            patch("pycin.api.requests.get") as get, patch("builtins.open", side_effect=AssertionError("Export must not open files")):
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(post_form, current, "/watchlist/export") for current in (client, second)]
            responses = [future.result(timeout=10) for future in futures]
    assert all(response.status_code == 200 for response in responses)
    assert all(response.headers["Cache-Control"] == "private, no-store" for response in responses)
    assert len(Calendar.from_ical(responses[0].data).walk("VEVENT")) == 1
    assert Calendar.from_ical(responses[1].data).walk("VEVENT") == []
    get.assert_not_called()


@pytest.mark.parametrize("starts_at", [
    datetime(2026, 3, 29, 0, 30, tzinfo=timezone.utc),
    datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc),
])
def test_export_crosses_both_dst_transitions_without_changing_duration(web, sign_in, post_form, starts_at):
    app, client, store = web
    sign_in(client)
    store.screenings[1].starts_at = starts_at
    store.screenings[1].movie.name = "Test, semicolon; newline\nUnicode: \u00e1rv\u00edzt\u0171r\u0151"
    post_form(client, "/main/api/add-to-watchlist/1")
    response = post_form(client, "/watchlist/export")
    event = Calendar.from_ical(response.data).walk("VEVENT")[0]
    assert event.decoded("DTSTART") == starts_at
    assert event.decoded("DTEND") == starts_at + timedelta(minutes=90)
    assert str(event["SUMMARY"]) == store.screenings[1].movie.name
    assert event.decoded("DTSTAMP").utcoffset() == timedelta(0)
    assert str(event["UID"]) == "screening-1@pycinwa"
