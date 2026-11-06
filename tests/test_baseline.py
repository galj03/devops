"""P3 route contracts with mocked database I/O; not PostgreSQL evidence."""

from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from icalendar import Calendar
from requests.exceptions import Timeout

from pycinwa.database.catalog import as_event


def test_search_filters_and_movie_page(web):
    app, client, store = web
    event = as_event(store.screenings[1])
    with patch("pycinwa.main.route.get_screenings", return_value=[event]):
        response = client.get("/main/?date=2026-11-07&title=baseline&max_length=90&cinemas=1126")
        assert response.status_code == 200
        assert b"Baseline Movie" in response.data
        assert b"Sign in to save" in response.data
        assert b"Baseline Movie" not in client.get("/main/?title=absent").data
    with patch("pycinwa.movies.controller.get_screenings", return_value=[event, event]):
        response = client.get("/movies/")
        assert response.status_code == 200
        assert response.data.count(b"Baseline Movie") == 1
    with client.session_transaction() as state:
        assert set(state) <= {"csrf_token"}


def test_watchlist_export_remove_and_reset(web, sign_in, post_form):
    app, client, store = web
    sign_in(client)
    assert post_form(client, "/main/api/add-to-watchlist/1").status_code == 302
    assert b"Baseline Movie" in client.get("/watchlist/").data
    for _ in range(2):
        response = post_form(client, "/watchlist/export")
        assert response.status_code == 200
        assert "attachment" in response.headers["Content-Disposition"]
        events = Calendar.from_ical(response.data).walk("VEVENT")
        assert len(events) == 1
        assert str(events[0]["SUMMARY"]) == "Baseline Movie"
        assert events[0].decoded("DTSTART") == datetime(2026, 11, 7, 17, tzinfo=timezone.utc)
        assert events[0].decoded("DTEND") == datetime(2026, 11, 7, 18, 30, tzinfo=timezone.utc)
        assert str(events[0]["UID"]) == "screening-1@pycinwa"
    assert post_form(client, "/main/api/remove-from-watchlist/1").status_code == 302
    post_form(client, "/main/api/add-to-watchlist/1")
    assert post_form(client, "/watchlist/reset").status_code == 302
    assert Calendar.from_ical(post_form(client, "/watchlist/export").data).walk("VEVENT") == []
    with client.session_transaction() as state:
        assert set(state) == {"user_id", "logged_in_at", "_permanent", "csrf_token"}


def test_unknown_screening_preserves_list_and_can_be_corrected(web, sign_in, post_form):
    app, client, store = web
    sign_in(client)
    post_form(client, "/main/api/add-to-watchlist/1")
    for operation in ("add-to-watchlist", "remove-from-watchlist"):
        response = post_form(client, "/main/api/" + operation + "/999")
        assert response.status_code == 404
        assert b"unchanged" in response.data
        assert store.items == {(1, 1)}
    assert post_form(client, "/main/api/remove-from-watchlist/1").status_code == 302
    assert post_form(client, "/main/api/add-to-watchlist/1").status_code == 302
    assert store.items == {(1, 1)}


def test_anonymous_entrypoints_and_get_mutations(web):
    app, client, store = web
    for path in ("/watchlist/", "/event-planner"):
        response = client.get(path, follow_redirects=True)
        assert response.status_code == 200
        assert b"Sign in" in response.data
    for path in ("/watchlist/reset", "/watchlist/export"):
        assert client.post(path).status_code == 302
    assert client.post("/main/api/add-to-watchlist/1").status_code == 401
    assert client.get("/main/api/add-to-watchlist/1").status_code == 405
    assert client.get("/main/api/remove-from-watchlist/1").status_code == 405
    assert store.items == set()


@pytest.mark.parametrize("query", ["date=invalid", "max_length=invalid", "max_length=0", "cinemas=unknown"])
def test_invalid_filters_are_client_errors(web, query):
    app, client, store = web
    with patch("pycinwa.main.route.get_screenings") as fetch:
        assert client.get("/main/?" + query).status_code == 400
        fetch.assert_not_called()


def test_upstream_timeout_does_not_affect_saved_list(web, sign_in, post_form):
    app, client, store = web
    sign_in(client)
    post_form(client, "/main/api/add-to-watchlist/1")
    # API timeout handling itself remains P4; persistence is independent.
    with patch("pycinwa.main.route.get_screenings", side_effect=Timeout("synthetic timeout")):
        with pytest.raises(Timeout):
            client.get("/main/")
    assert client.get("/watchlist/").status_code == 200
    assert len(Calendar.from_ical(post_form(client, "/watchlist/export").data).walk("VEVENT")) == 1


def test_not_found_retains_http_status(web):
    app, client, store = web
    assert client.get("/not-a-route").status_code == 404


def test_duplicate_adds_are_idempotent_and_lists_are_isolated(web, sign_in, post_form):
    app, client, store = web
    second = app.test_client()
    sign_in(client, 1)
    sign_in(second, 2)
    for _ in range(2):
        assert post_form(client, "/main/api/add-to-watchlist/1").status_code == 302
    assert store.items == {(1, 1)}
    assert b"Baseline Movie" not in second.get("/watchlist/").data
    assert post_form(second, "/main/api/remove-from-watchlist/1").status_code == 404
    post_form(second, "/watchlist/reset")
    assert store.items == {(1, 1)}
    assert Calendar.from_ical(post_form(second, "/watchlist/export").data).walk("VEVENT") == []
