from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest
from requests.exceptions import ConnectionError, Timeout

from pycin.api import UpstreamError, parse_timestamp, validate_settings
from pycin.pycin import CINEMAS, fetch_events, fetch_raw_cinemas, fetch_raw_events


@pytest.fixture
def api_body():
    return {
        "films": [{
            "id": "0002", "name": "Test Movie", "length": 90,
            "videoLink": None, "posterLink": "https://example.invalid/poster",
            "attributeIds": ["2d"],
        }],
        "events": [{
            "id": "0001", "filmId": "0002", "eventDateTime": "2026-11-07T18:00:00",
            "soldOut": False, "bookingLink": "https://example.invalid/booking", "attributeIds": [],
        }],
    }


def api_response(body=None, status=200):
    response = Mock(status_code=status)
    response.json.return_value = {"body": body}
    return response


def test_configured_endpoint_and_timeouts_are_used(web, api_body):
    app, client, store = web
    app.config.update(
        CINEMA_API_BASE_URL="https://example.invalid/api",
        CINEMA_API_CONNECT_TIMEOUT=0.25, CINEMA_API_READ_TIMEOUT=0.5,
    )
    response = api_response(api_body)
    with app.app_context(), patch("pycin.api.requests.get", return_value=response) as get:
        films, events = fetch_raw_events(CINEMAS[0], "2026-11-07")
    assert films == api_body["films"]
    assert events == api_body["events"]
    get.assert_called_once_with(
        "https://example.invalid/api/film-events/in-cinema/1124/at-date/2026-11-07?attr=&lang=en_GB",
        timeout=(0.25, 0.5), allow_redirects=False,
    )
    response.close.assert_called_once()


def test_worker_context_reads_api_settings_from_environment(monkeypatch, api_body):
    monkeypatch.setenv("CINEMA_API_BASE_URL", "https://worker.example.invalid/api")
    monkeypatch.setenv("CINEMA_API_CONNECT_TIMEOUT", "0.25")
    monkeypatch.setenv("CINEMA_API_READ_TIMEOUT", "0.5")
    response = api_response(api_body)
    with patch("pycin.api.requests.get", return_value=response) as get:
        fetch_raw_events(CINEMAS[0], "2026-11-07")
    get.assert_called_once_with(
        "https://worker.example.invalid/api/film-events/in-cinema/1124/at-date/2026-11-07?attr=&lang=en_GB",
        timeout=(0.25, 0.5), allow_redirects=False,
    )


@pytest.mark.parametrize("failure", [Timeout("synthetic"), ConnectionError("synthetic"), 429, 500, 502, 503, 504])
def test_only_transient_get_failures_retry_once(failure, api_body):
    first = api_response(status=failure) if isinstance(failure, int) else failure
    second = api_response(api_body)
    with patch("pycin.api.requests.get", side_effect=[first, second]) as get, \
            patch("pycin.api.time.sleep") as sleep:
        assert fetch_raw_events(CINEMAS[0], "2026-11-07")[1] == api_body["events"]
    assert get.call_count == 2
    sleep.assert_called_once_with(0.1)
    if isinstance(failure, int):
        first.close.assert_called_once()


@pytest.mark.parametrize("failure", [Timeout("synthetic"), ConnectionError("synthetic"), 503])
def test_retry_exhaustion_is_explicit_and_bounded(failure):
    response = api_response(status=failure) if isinstance(failure, int) else failure
    with patch("pycin.api.requests.get", side_effect=[response, response]) as get, \
            patch("pycin.api.time.sleep"):
        with pytest.raises(UpstreamError):
            fetch_raw_events(CINEMAS[0], "2026-11-07")
    assert get.call_count == 2


@pytest.mark.parametrize("status", [301, 400, 401, 403, 404, 422])
def test_permanent_http_errors_and_redirects_do_not_retry(status):
    response = api_response(status=status)
    with patch("pycin.api.requests.get", return_value=response) as get:
        with pytest.raises(UpstreamError):
            fetch_raw_events(CINEMAS[0], "2026-11-07")
    get.assert_called_once()
    response.json.assert_not_called()
    response.close.assert_called_once()


@pytest.mark.parametrize("payload", [None, [], {}, {"body": []}, {"body": None}])
def test_invalid_json_envelope_is_not_an_empty_result(payload):
    response = api_response()
    response.json.return_value = payload
    with patch("pycin.api.requests.get", return_value=response) as get:
        with pytest.raises(UpstreamError):
            fetch_raw_events(CINEMAS[0], "2026-11-07")
    get.assert_called_once()


def test_malformed_json_is_not_retried_or_exposed():
    response = api_response()
    response.json.side_effect = ValueError("synthetic-private-response-content")
    with patch("pycin.api.requests.get", return_value=response) as get:
        with pytest.raises(UpstreamError) as error:
            fetch_raw_events(CINEMAS[0], "2026-11-07")
    assert "synthetic-private" not in str(error.value)
    get.assert_called_once()
    response.close.assert_called_once()


@pytest.mark.parametrize("collection,field,value", [
    ("films", "length", 0), ("films", "length", -1), ("films", "length", True),
    ("films", "length", "90"), ("films", "length", 2147483648),
    ("films", "name", ""), ("films", "name", None), ("films", "id", False),
    ("films", "attributeIds", {}), ("films", "posterLink", "javascript:alert(1)"),
    ("events", "filmId", "missing"), ("events", "id", ""),
    ("events", "eventDateTime", "invalid"), ("events", "eventDateTime", "2026-11-08T18:00:00"),
    ("events", "soldOut", "false"), ("events", "attributeIds", [1]),
    ("events", "bookingLink", "javascript:alert(1)"),
])
def test_invalid_fields_are_rejected_before_factory(collection, field, value, api_body):
    api_body[collection][0][field] = value
    with patch("pycin.api.requests.get", return_value=api_response(api_body)) as get:
        with pytest.raises(UpstreamError):
            fetch_raw_events(CINEMAS[0], "2026-11-07")
    get.assert_called_once()


@pytest.mark.parametrize("mutation", ["missing", "not_list", "not_record", "duplicate_film", "duplicate_event"])
def test_entire_response_is_validated(api_body, mutation):
    if mutation == "missing":
        del api_body["events"][0]["filmId"]
    elif mutation == "not_list":
        api_body["films"] = {}
    elif mutation == "not_record":
        api_body["events"] = [None]
    elif mutation == "duplicate_film":
        api_body["films"].append(deepcopy(api_body["films"][0]))
    else:
        api_body["events"].append(deepcopy(api_body["events"][0]))
    with patch("pycin.api.requests.get", return_value=api_response(api_body)):
        with pytest.raises(UpstreamError):
            fetch_raw_events(CINEMAS[0], "2026-11-07")


def test_empty_success_and_cinema_validation():
    with patch("pycin.api.requests.get", return_value=api_response({"films": [], "events": []})):
        assert fetch_raw_events(CINEMAS[0], "2026-11-07") == ([], [])
    with patch("pycin.api.requests.get", return_value=api_response({"cinemas": [{"id": "001", "displayName": "Cinema"}]})):
        assert fetch_raw_cinemas("2026-11-07") == [{"id": "001", "displayName": "Cinema"}]
    with patch("pycin.api.requests.get", return_value=api_response({"cinemas": [{"id": "", "displayName": "Cinema"}]})):
        with pytest.raises(UpstreamError):
            fetch_raw_cinemas("2026-11-07")


def test_external_ids_normalize_without_collapsing_cinemas(api_body):
    api_body["films"][0]["id"] = 2
    api_body["events"][0]["filmId"] = "2"
    with patch("pycin.api.requests.get", return_value=api_response(api_body)):
        events = list(fetch_events([datetime(2026, 11, 7)], CINEMAS[:2]).select())
    assert len(events) == 2
    assert {event.cinema.id for event in events} == {"1124", "1133"}


@pytest.mark.parametrize("value,utc,offset", [
    ("2026-01-07T18:00:00", datetime(2026, 1, 7, 17, tzinfo=timezone.utc), 1),
    ("2026-07-07T18:00:00", datetime(2026, 7, 7, 16, tzinfo=timezone.utc), 2),
    ("2026-10-25T02:30:00+02:00", datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc), 2),
    ("2026-10-25T02:30:00+01:00", datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc), 1),
    ("2026-11-07T17:00:00Z", datetime(2026, 11, 7, 17, tzinfo=timezone.utc), 1),
])
def test_budapest_timestamps_have_verified_utc_instants(value, utc, offset):
    parsed = parse_timestamp(value)
    assert parsed.astimezone(timezone.utc) == utc
    assert parsed.utcoffset() == timedelta(hours=offset)


@pytest.mark.parametrize("value", [
    "2026-03-29T02:30:00", "2026-10-25T02:30:00", "2026-02-30T18:00:00",
    "2026-11-07", "2026-11-07T25:00:00", "2026-11-07T18:00:00+02:99",
])
def test_invalid_or_ambiguous_local_timestamps_are_rejected(value):
    with pytest.raises(ValueError):
        parse_timestamp(value)


@pytest.mark.parametrize("base,connect,read", [
    ("file:///tmp", 2, 5), ("https://user:password@example.invalid/", 2, 5),
    ("https://example.invalid/?secret=x", 2, 5),
    ("https://example.invalid/", 0, 5), ("https://example.invalid/", 2, -1),
    ("https://example.invalid/", float("inf"), 5), ("https://example.invalid/", 2, float("nan")),
])
def test_bad_api_configuration_fails_explicitly(base, connect, read):
    with pytest.raises(ValueError):
        validate_settings(base, connect, read)
