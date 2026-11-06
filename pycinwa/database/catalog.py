from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload

from pycin import CINEMAS, fetch_events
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
    return models.Event(
        screening.id, screening.booking_link,
        models.Movie(
            movie.id, movie.name, movie.length_minutes, movie.video_link,
            movie.poster_link, movie.attributes,
        ),
        screening.starts_at.astimezone(BUDAPEST),
        models.Cinema(screening.cinema.id, screening.cinema.name),
        screening.sold_out, screening.attributes,
    )


def store_events(cinema: models.Cinema, day: date, events: list[models.Event]) -> None:
    now = datetime.now(timezone.utc)
    start, end = day_bounds(day)
    with transaction(database_engine()) as db:
        db.execute(insert(Cinema).values(id=str(cinema.id), name=cinema.name).on_conflict_do_update(
            index_elements=[Cinema.id], set_={"name": cinema.name},
        ))
        db.execute(update(Screening).where(
            Screening.cinema_id == str(cinema.id),
            Screening.starts_at >= start, Screening.starts_at < end,
        ).values(is_current=False))
        for event in events:
            if str(event.cinema.id) != str(cinema.id):
                raise ValueError("Fetched screening belongs to another cinema.")
            starts_at = event.date
            if starts_at.utcoffset() is None:
                starts_at = starts_at.replace(tzinfo=BUDAPEST)
            if starts_at.astimezone(BUDAPEST).date() != day:
                raise ValueError("Fetched screening belongs to another local date.")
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
            fresh = state is not None and now - state.last_success_at < timedelta(minutes=15)
        if not fresh:
            events = list(fetch_events([datetime.combine(day, time.min)], [cinema]).select())
            store_events(cinema, day, events)
    start, end = day_bounds(day)
    with transaction(database_engine()) as db:
        statement = select(Screening).options(
            joinedload(Screening.movie), joinedload(Screening.cinema),
        ).where(
            Screening.cinema_id.in_([str(cinema.id) for cinema in cinemas]),
            Screening.starts_at >= start, Screening.starts_at < end, Screening.is_current,
        ).order_by(Screening.starts_at, Screening.id)
        return [as_event(screening) for screening in db.scalars(statement)]
