from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest
from icalendar import Calendar
from sqlalchemy.dialects.postgresql import dialect
from werkzeug.exceptions import NotFound

from pycin.pycin import Query
from pycinwa.database.catalog import as_event, day_bounds, get_screenings, store_events
from pycinwa.watchlist.controller import WatchlistController


def test_budapest_day_bounds_observe_dst():
    start, end = day_bounds(date(2026, 10, 25))
    assert end.astimezone(timezone.utc) - start.astimezone(timezone.utc) == timedelta(hours=25)
    start, end = day_bounds(date(2026, 3, 29))
    assert end.astimezone(timezone.utc) - start.astimezone(timezone.utc) == timedelta(hours=23)


@pytest.mark.parametrize("fresh,result_count", [(True, 1), (True, 0), (False, 1)])
def test_database_cache_reuses_empty_results_and_refreshes_expired_data(web, fresh, result_count):
    app, client, store = web
    screening = store.screenings[1]
    cinema = as_event(screening).cinema
    db = Mock()
    db.get.return_value = SimpleNamespace(
        last_success_at=datetime.now(timezone.utc) - timedelta(minutes=1 if fresh else 16),
        result_count=result_count,
    )
    db.scalars.return_value = [screening] if result_count else []

    @contextmanager
    def mock_transaction(engine):
        yield db

    with app.app_context(), patch("pycinwa.database.catalog.transaction", mock_transaction), \
            patch("pycinwa.database.catalog.CINEMAS", [cinema]), \
            patch("pycinwa.database.catalog.fetch_events", return_value=Query([as_event(screening)])) as fetch, \
            patch("pycinwa.database.catalog.store_events") as persist:
        result = get_screenings(date(2026, 11, 7))
        assert len(result) == (1 if result_count else 0)
        assert fetch.call_count == (0 if fresh else 1)
        assert persist.call_count == (0 if fresh else 1)
        statement = db.scalars.call_args.args[0]
        assert "screenings.is_current" in str(statement)


def test_catalog_upserts_by_cinema_external_id_and_stores_local_date(web):
    app, client, store = web
    event = as_event(store.screenings[1])
    event.id = "0001"
    event.date = event.date.replace(tzinfo=None)
    db = Mock()

    @contextmanager
    def mock_transaction(engine):
        yield db

    with app.app_context(), patch("pycinwa.database.catalog.transaction", mock_transaction):
        store_events(event.cinema, date(2026, 11, 7), [event])
    statements = [call.args[0] for call in db.execute.call_args_list]
    assert len(statements) == 5
    screening_insert = statements[3]
    assert "ON CONFLICT (cinema_id, external_id) DO UPDATE" in str(screening_insert.compile(dialect=dialect()))
    params = screening_insert.compile().params
    assert params["external_id"] == "0001"
    assert params["starts_at"].utcoffset() == timedelta(hours=1)
    assert statements[-1].compile().params["local_date"] == date(2026, 11, 7)
    assert statements[-1].compile().params["result_count"] == 1


def test_watchlist_statements_always_scope_user_and_do_not_duplicate(web, sign_in, post_form):
    app, client, store = web
    sign_in(client, 2)
    post_form(client, "/main/api/add-to-watchlist/1")
    client.get("/watchlist/")
    post_form(client, "/main/api/remove-from-watchlist/1")
    post_form(client, "/watchlist/reset")
    statements = [statement for statement in store.statements if "watchlist_items" in str(statement)]
    assert len(statements) == 4
    for statement in statements:
        params = statement.compile().params
        assert params.get("user_id", params.get("user_id_1")) == 2
    assert "ON CONFLICT (user_id, screening_id) DO NOTHING" in str(statements[0])


def test_export_duration_across_dst_is_elapsed_time(web, sign_in, post_form):
    app, client, store = web
    sign_in(client)
    store.screenings[1].starts_at = datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc)
    post_form(client, "/main/api/add-to-watchlist/1")
    response = post_form(client, "/watchlist/export")
    event = Calendar.from_ical(response.data).walk("VEVENT")[0]
    assert event.decoded("DTEND") - event.decoded("DTSTART") == timedelta(minutes=90)
    assert as_event(store.screenings[1]).date.tzinfo == ZoneInfo("Europe/Budapest")


def test_unknown_screening_does_not_issue_an_insert(web, sign_in):
    app, client, store = web
    sign_in(client)
    with app.test_request_context():
        from flask import g
        g.user = {"id": 1}
        with pytest.raises(NotFound):
            WatchlistController().add_to_list(999)
    assert store.statements == []
