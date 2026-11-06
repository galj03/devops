from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from icalendar import Calendar
from requests.exceptions import Timeout
from sqlalchemy.exc import OperationalError

from pycinwa.database.catalog import as_event, store_events
from pycinwa.watchlist.controller import WatchlistController
from tests.test_api import api_body, api_response

__all__ = ["api_body"]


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
    return app, client, store, db


@pytest.mark.parametrize("page", ["/main/?date=2026-11-07", "/movies/"])
def test_timeout_shows_saved_data_and_refresh_time_on_both_pages(cached_catalog, page):
    app, client, store, db = cached_catalog
    with patch("pycin.api.requests.get", side_effect=Timeout("synthetic")) as get, \
            patch("pycin.api.time.sleep"), patch("pycinwa.database.catalog.store_events") as persist:
        response = client.get(page)
    assert response.status_code == 200
    assert b"Baseline Movie" in response.data
    assert b"Refresh failed for Baseline Cinema" in response.data
    assert b"last successful refresh: 2026-11-06T13:00:00+01:00" in response.data
    persist.assert_not_called()
    assert get.call_count == 2


def test_stale_empty_success_is_not_confused_with_no_previous_fetch(cached_catalog):
    app, client, store, db = cached_catalog
    db.get.return_value.result_count = 0
    db.scalars.return_value = []
    with patch("pycin.api.requests.get", side_effect=Timeout("synthetic")), patch("pycin.api.time.sleep"):
        response = client.get("/main/?date=2026-11-07")
    assert response.status_code == 200
    assert b"Showing saved data" in response.data
    assert b"There are no events matching" in response.data


@pytest.mark.parametrize("page", ["/main/?date=2026-11-07", "/movies/"])
def test_no_previous_fetch_is_503_and_saved_list_remains_usable(cached_catalog, sign_in, post_form, page):
    app, client, store, db = cached_catalog
    sign_in(client)
    post_form(client, "/main/api/add-to-watchlist/1")
    db.get.return_value = None
    with patch("pycin.api.requests.get", side_effect=Timeout("synthetic")) as get, patch("pycin.api.time.sleep"):
        response = client.get(page)
        assert response.status_code == 503
        assert b"Your saved watchlist and export remain available" in response.data
        assert b"Baseline Movie" in client.get("/watchlist/").data
        events = Calendar.from_ical(post_form(client, "/watchlist/export").data).walk("VEVENT")
        assert len(events) == 1
        assert get.call_count == 2
    assert store.items == {(1, 1)}


@pytest.mark.parametrize("failure", ["json", "missing", "duration", "date"])
def test_bad_payload_never_calls_persistence(cached_catalog, api_body, failure):
    app, client, store, db = cached_catalog
    response = api_response(api_body)
    if failure == "json":
        response.json.side_effect = ValueError("synthetic")
    elif failure == "missing":
        del api_body["events"][0]["filmId"]
    elif failure == "duration":
        api_body["films"][0]["length"] = 0
    else:
        api_body["events"][0]["eventDateTime"] = "2026-11-08T18:00:00"
    with patch("pycin.api.requests.get", return_value=response), \
            patch("pycinwa.database.catalog.store_events") as persist:
        page = client.get("/main/?date=2026-11-07")
    assert page.status_code == 200
    assert b"Showing saved data" in page.data
    persist.assert_not_called()


def test_failure_then_recovery_removes_warning_and_persists(cached_catalog, api_body):
    app, client, store, db = cached_catalog
    with patch("pycin.api.requests.get", side_effect=Timeout("synthetic")), patch("pycin.api.time.sleep"):
        assert b"Refresh failed" in client.get("/main/?date=2026-11-07").data
    with patch("pycin.api.requests.get", return_value=api_response(api_body)), \
            patch("pycinwa.database.catalog.store_events") as persist:
        response = client.get("/main/?date=2026-11-07")
    assert response.status_code == 200
    assert b"Refresh failed" not in response.data
    persist.assert_called_once()
    events = persist.call_args.args[2]
    assert events[0].date.astimezone(timezone.utc) == datetime(2026, 11, 7, 17, tzinfo=timezone.utc)


def test_database_failure_is_503_not_api_fallback(cached_catalog):
    app, client, store, db = cached_catalog
    db.get.side_effect = OperationalError("synthetic", {}, Exception("synthetic"))
    with patch("pycin.api.requests.get") as get:
        response = client.get("/main/?date=2026-11-07")
    assert response.status_code == 503
    assert b"Database unavailable" in response.data
    assert b"Showing saved data" not in response.data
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
