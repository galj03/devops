import logging
import math
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests
from flask import current_app, has_app_context

DEFAULT_BASE_URL = "https://www.cinemacity.hu/hu/data-api-service/v1/quickbook/10102/"
BUDAPEST = ZoneInfo("Europe/Budapest")
logger = logging.getLogger(__name__)


class UpstreamError(Exception):
    """An unavailable or invalid Cinema City response, never an empty result."""


def validate_settings(base_url: str, connect_timeout: float, read_timeout: float) -> None:
    if not isinstance(base_url, str):
        raise ValueError("CINEMA_API_BASE_URL must be a string.")
    url = urlsplit(base_url)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("CINEMA_API_BASE_URL must be an HTTP(S) base URL without credentials, query or fragment.")
    for timeout in (connect_timeout, read_timeout):
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Cinema API timeouts must be finite positive numbers.")


def local_timestamp(value: datetime) -> datetime:
    if value.utcoffset() is not None:
        return value.astimezone(BUDAPEST)
    first = value.replace(tzinfo=BUDAPEST, fold=0)
    second = value.replace(tzinfo=BUDAPEST, fold=1)
    roundtrip = first.astimezone(timezone.utc).astimezone(BUDAPEST).replace(tzinfo=None)
    if roundtrip != value:
        raise ValueError("Screening time does not exist in Europe/Budapest.")
    if first.utcoffset() != second.utcoffset():
        raise ValueError("Ambiguous screening time requires an explicit UTC offset.")
    return first


def parse_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?", value,
    ):
        raise ValueError("Invalid screening timestamp.")
    return local_timestamp(datetime.fromisoformat(value))


def response_body(response: requests.Response) -> dict:
    if response.status_code != 200:
        logger.warning("Cinema API unexpected HTTP status=%d.", response.status_code)
        raise UpstreamError("Cinema City returned an unsuccessful response.")
    try:
        payload = response.json()
    except ValueError as exc:
        logger.warning("Cinema API returned invalid JSON.")
        raise UpstreamError("Cinema City returned invalid data.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("body"), dict):
        logger.warning("Cinema API response has no object body.")
        raise UpstreamError("Cinema City returned invalid data.")
    return payload["body"]


def request_body(path: str) -> dict:
    config = current_app.config if has_app_context() else {}
    base = config.get("CINEMA_API_BASE_URL", os.environ.get("CINEMA_API_BASE_URL", DEFAULT_BASE_URL))
    timeout = (
        config["CINEMA_API_CONNECT_TIMEOUT"]
        if "CINEMA_API_CONNECT_TIMEOUT" in config
        else float(os.environ.get("CINEMA_API_CONNECT_TIMEOUT", "2")),
        config["CINEMA_API_READ_TIMEOUT"]
        if "CINEMA_API_READ_TIMEOUT" in config
        else float(os.environ.get("CINEMA_API_READ_TIMEOUT", "5")),
    )
    validate_settings(base, *timeout)
    for attempt in range(2):
        try:
            response = requests.get(base.rstrip("/") + "/" + path, timeout=timeout, allow_redirects=False)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            logger.warning("Cinema API transport failure (%s), attempt=%d.", type(exc).__name__, attempt + 1)
            if attempt == 0:
                time.sleep(0.1)
                continue
            raise UpstreamError("Cinema City is temporarily unavailable.") from exc
        except requests.exceptions.RequestException as exc:
            logger.warning("Cinema API request failure (%s).", type(exc).__name__)
            raise UpstreamError("Cinema City could not be queried.") from exc
        try:
            status = response.status_code
            if status in (429, 500, 502, 503, 504) and attempt == 0:
                logger.warning("Cinema API transient HTTP status=%d, attempt=1.", status)
                time.sleep(0.1)
                continue
            return response_body(response)
        finally:
            response.close()
    raise RuntimeError("Cinema API retry loop exhausted unexpectedly.")


def identifier(value) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value).strip():
        raise ValueError("Invalid external identifier.")
    return str(value)


def attributes(value) -> None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("Invalid attributes.")


def link(value, optional: bool = False) -> None:
    if optional and value in (None, ""):
        return
    if not isinstance(value, str):
        raise ValueError("Invalid link.")
    url = urlsplit(value)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
        raise ValueError("Invalid HTTP(S) link.")


def records(body: dict, key: str) -> list[dict]:
    value = body.get(key)
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError("Invalid record list.")
    return value


def validated_events(body: dict, day: str) -> tuple[list[dict], list[dict]]:
    try:
        films, events = records(body, "films"), records(body, "events")
        movie_ids = set()
        for film in films:
            movie_id = identifier(film["id"])
            if movie_id in movie_ids or not isinstance(film["name"], str) or not film["name"].strip():
                raise ValueError("Invalid or duplicate film.")
            movie_ids.add(movie_id)
            length = film["length"]
            if type(length) is not int or not 0 < length <= 2147483647:
                raise ValueError("Invalid movie duration.")
            attributes(film["attributeIds"])
            link(film["videoLink"], optional=True)
            link(film["posterLink"], optional=True)
        event_ids = set()
        for event in events:
            event_id = identifier(event["id"])
            if event_id in event_ids or identifier(event["filmId"]) not in movie_ids:
                raise ValueError("Duplicate event or unknown film.")
            event_ids.add(event_id)
            if parse_timestamp(event["eventDateTime"]).date().isoformat() != day:
                raise ValueError("Screening belongs to another local date.")
            if not isinstance(event["soldOut"], bool):
                raise ValueError("Invalid sold-out flag.")
            attributes(event["attributeIds"])
            link(event["bookingLink"])
        return films, events
    except (KeyError, ValueError, TypeError, OverflowError) as exc:
        logger.warning("Cinema API film/event validation failed (%s).", type(exc).__name__)
        raise UpstreamError("Cinema City returned invalid film or screening data.") from exc


def validated_cinemas(body: dict) -> list[dict]:
    try:
        cinemas = records(body, "cinemas")
        seen = set()
        for cinema in cinemas:
            cinema_id = identifier(cinema["id"])
            if cinema_id in seen or not isinstance(cinema["displayName"], str) or not cinema["displayName"].strip():
                raise ValueError("Invalid or duplicate cinema.")
            seen.add(cinema_id)
        return cinemas
    except (KeyError, ValueError, TypeError) as exc:
        logger.warning("Cinema API cinema validation failed (%s).", type(exc).__name__)
        raise UpstreamError("Cinema City returned invalid cinema data.") from exc
