from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from icalendar import Calendar
from werkzeug.security import generate_password_hash

from pycin.api import UpstreamError, parse_timestamp, validated_events
from pycin.pycin import CinemaEventFactory
from pycinwa.auth import HASH_METHOD, validate_registration
from pycinwa.main.route import apply_filters
from pycinwa.models.models import Cinema, Event, Movie
from pycinwa.movies.controller import fetch_distinct_movies
from tests.test_api import api_body

__all__ = ["api_body"]
pytestmark = pytest.mark.unit


def test_u1_event_identity_relationships_and_time():
    cinema = Cinema("001", "Test Cinema")
    movie = Movie("002", "Test Movie", 90, None, None, [])
    event = CinemaEventFactory.create_event(
        id="003", movie=movie, cinema=cinema, eventDateTime="2026-11-07T18:00:00",
        soldOut=False, bookingLink="https://example.invalid/booking", attributeIds=["2d"],
    )
    assert (event.id, event.movie, event.cinema) == ("003", movie, cinema)
    assert event.date.astimezone(timezone.utc) == datetime(2026, 11, 7, 17, tzinfo=timezone.utc)
    assert not event.sold_out and event.attributes == ("2d",)
    assert event.booking_link == "https://example.invalid/booking"


def test_u2_movie_fields():
    movie = CinemaEventFactory.create_movie(
        id="002", name="Test Movie", length=90, videoLink="https://example.invalid/video",
        posterLink="https://example.invalid/poster", attributeIds=["2d"],
    )
    assert (movie.id, movie.name, movie.length) == ("002", "Test Movie", 90)
    assert movie.video_link == "https://example.invalid/video"
    assert movie.poster_link == "https://example.invalid/poster"
    assert movie.attributes == ("2d",)


def test_u3_cinema_preserves_identifier_and_name():
    cinema = CinemaEventFactory.create_cinema(id="001", displayName="Test Cinema")
    assert (cinema.id, cinema.name) == ("001", "Test Cinema")


def test_u4_combined_filters_and_duration_boundary(web):
    app, client, store = web
    from pycinwa.database.catalog import as_event
    event = as_event(store.screenings[1])
    args = {"title": "BASELINE", "max_length": "90", "cinemas": "1126"}
    assert apply_filters([event], args) == [event]
    for changed in ({"max_length": "89"}, {"title": "missing"}, {"cinemas": "1124"}):
        assert apply_filters([event], {**args, **changed}) == []
    assert apply_filters([event], {"allCinemas": "on", "cinemas": "1124"}) == [event]


def test_u5_distinct_movies_empty_and_repeated():
    movie = Movie("002", "Test Movie", 90, None, None, [])
    events = [Event(str(i), None, movie, datetime(2026, 11, 7), None, False, []) for i in (1, 2)]
    with patch("pycinwa.movies.controller.get_screenings", return_value=[]) as get:
        assert fetch_distinct_movies() == []
        get.return_value = events
        assert fetch_distinct_movies() == [movie]


def test_u6_invalid_date_and_duration_never_fetch(web):
    app, client, store = web
    with patch("pycinwa.main.route.get_screenings") as get:
        for query in ("date=2026-02-30", "date=2026-1-7", "max_length=0", "max_length=-1", "max_length=abc"):
            assert client.get("/main/?" + query).status_code == 400
    get.assert_not_called()


def test_u7_export_midnight_and_dst(web, sign_in, post_form):
    app, client, store = web
    sign_in(client)
    post_form(client, "/main/api/add-to-watchlist/1")
    screening = store.screenings[1]
    for start in ("2026-11-07T23:30:00", "2026-03-29T01:30:00", "2026-10-25T02:30:00+02:00"):
        screening.starts_at = parse_timestamp(start).astimezone(timezone.utc)
        event = Calendar.from_ical(post_form(client, "/watchlist/export").data).walk("VEVENT")[0]
        assert event.decoded("DTSTART") == screening.starts_at
        assert event.decoded("DTEND") - event.decoded("DTSTART") == timedelta(minutes=90)
    for start in ("2026-03-29T02:30:00", "2026-10-25T02:30:00"):
        with pytest.raises(ValueError):
            parse_timestamp(start)


def test_u8_invalid_api_records_are_not_domain_data(api_body):
    assert len(validated_events(api_body, "2026-11-07")[1]) == 1
    for key, value in (("filmId", None), ("soldOut", "false"), ("eventDateTime", "bad")):
        body = deepcopy(api_body)
        body["events"][0][key] = value
        with pytest.raises(UpstreamError):
            validated_events(body, "2026-11-07")
    del api_body["films"][0]["length"]
    with pytest.raises(UpstreamError):
        validated_events(api_body, "2026-11-07")


def test_u9_account_boundaries_and_password_authentication(web, post_form):
    app, client, store = web
    for username, password in (("abc", "x" * 12), ("a" * 64, "x" * 128)):
        assert validate_registration(username, password, password) is None
    for username, password, confirmation in (
        ("ab", "x" * 12, "x" * 12), ("a" * 65, "x" * 12, "x" * 12),
        ("valid", "x" * 11, "x" * 11), ("valid", "x" * 129, "x" * 129),
        ("valid", "x" * 12, "different"),
    ):
        assert validate_registration(username, password, confirmation)
    store.users[1].password_hash = generate_password_hash("synthetic-password", method=HASH_METHOD)
    client.get("/auth/login")
    for username, password, status in (
        ("User1", "wrong", 401), ("Nobody", "synthetic-password", 401),
        ("USER1", "synthetic-password", 302),
    ):
        assert post_form(client, "/auth/login", {"username": username, "password": password}).status_code == status
