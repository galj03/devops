from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import current_app, g, has_request_context
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload

from pycin import CINEMAS, fetch_events
from pycin.api import UpstreamError, local_timestamp
from pycinwa.auth import database_engine
from pycinwa.database import Cinema, FetchState, Movie, Screening, transaction
from pycinwa.models import models

BUDAPEST = ZoneInfo("Europe/Budapest")


def day_bounds(day: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(day, time.min, BUDAPEST),
        datetime.combine(day + timedelta(days=1), time.min, BUDAPEST),
    )


def as_event(screening: Screening) -> models.Event:
    movie = screening.movie
    event = models.Event(
        screening.id, screening.booking_link,
        models.Movie(
            movie.id, movie.name, movie.length_minutes, movie.video_link,
            movie.poster_link, movie.attributes,
        ),
        screening.starts_at.astimezone(BUDAPEST),
        models.Cinema(screening.cinema.id, screening.cinema.name),
        screening.sold_out, screening.attributes,
    )
    event.is_current = screening.is_current
    event.updated_at = screening.updated_at.astimezone(BUDAPEST) if screening.updated_at else None
    event.is_stale = event.updated_at is not None and datetime.now(timezone.utc) - event.updated_at >= timedelta(minutes=15)
    return event


def store_events(cinema: models.Cinema, day: date, events: list[models.Event]) -> None:
    now = datetime.now(timezone.utc)
    start, end = day_bounds(day)
    seen = set()
    for event in events:
        if str(event.cinema.id) != str(cinema.id):
            raise ValueError("Fetched screening belongs to another cinema.")
        event.date = local_timestamp(event.date)
        if event.date.date() != day:
            raise ValueError("Fetched screening belongs to another local date.")
        if str(event.id) in seen:
            raise ValueError("Duplicate fetched screening.")
        seen.add(str(event.id))
        if type(event.movie.length) is not int or not 0 < event.movie.length <= 2147483647:
            raise ValueError("Fetched movie duration must be a positive database integer.")
    with transaction(database_engine()) as db:
        db.execute(insert(Cinema).values(id=str(cinema.id), name=cinema.name).on_conflict_do_update(
            index_elements=[Cinema.id], set_={"name": cinema.name},
        ))
        db.execute(update(Screening).where(
            Screening.cinema_id == str(cinema.id),
            Screening.starts_at >= start, Screening.starts_at < end,
        ).values(is_current=False))
        for event in events:
            starts_at = event.date
            movie = event.movie
            movie_values = {
                "id": str(movie.id), "name": movie.name,
                "length_minutes": movie.length, "video_link": movie.video_link,
                "poster_link": movie.poster_link, "attributes": list(movie.attributes),
            }
            db.execute(insert(Movie).values(**movie_values).on_conflict_do_update(
                index_elements=[Movie.id],
                set_={key: value for key, value in movie_values.items() if key != "id"},
            ))
            screening_values = {
                "external_id": str(event.id), "cinema_id": str(cinema.id),
                "movie_id": str(movie.id), "starts_at": starts_at,
                "booking_link": event.booking_link, "sold_out": event.sold_out,
                "attributes": list(event.attributes), "updated_at": now, "is_current": True,
            }
            db.execute(insert(Screening).values(**screening_values).on_conflict_do_update(
                index_elements=[Screening.cinema_id, Screening.external_id],
                set_={key: value for key, value in screening_values.items()
                      if key not in ("cinema_id", "external_id")},
            ))
        db.execute(insert(FetchState).values(
            cinema_id=str(cinema.id), local_date=day,
            last_success_at=now, result_count=len(events),
        ).on_conflict_do_update(
            index_elements=[FetchState.cinema_id, FetchState.local_date],
            set_={"last_success_at": now, "result_count": len(events)},
        ))


def get_screenings(day: date, cinema_id: str | None = None) -> list[models.Event]:
    cinemas = [cinema for cinema in CINEMAS if cinema_id is None or str(cinema.id) == cinema_id]
    now = datetime.now(timezone.utc)
    for cinema in cinemas:
        with transaction(database_engine()) as db:
            state = db.get(FetchState, (str(cinema.id), day))
            last_success = state.last_success_at if state is not None else None
            fresh = last_success is not None and now - last_success < timedelta(minutes=15)
        if not fresh:
            try:
                events = list(fetch_events([datetime.combine(day, time.min)], [cinema]).select())
                store_events(cinema, day, events)
            except UpstreamError:
                current_app.logger.warning(
                    "Cinema refresh failed: cinema=%s day=%s cached=%s.",
                    cinema.id, day, last_success is not None,
                )
                if last_success is None:
                    raise
                if has_request_context():
                    warnings = g.setdefault("catalog_warnings", [])
                    warnings.append({
                        "cinema": cinema.name, "day": day,
                        "last_success": last_success.astimezone(BUDAPEST).isoformat(),
                    })
    start, end = day_bounds(day)
    with transaction(database_engine()) as db:
        statement = select(Screening).options(
            joinedload(Screening.movie), joinedload(Screening.cinema),
        ).where(
            Screening.cinema_id.in_([str(cinema.id) for cinema in cinemas]),
            Screening.starts_at >= start, Screening.starts_at < end, Screening.is_current,
        ).order_by(Screening.starts_at, Screening.id)
        return [as_event(screening) for screening in db.scalars(statement)]
