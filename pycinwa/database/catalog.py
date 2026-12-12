from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import g, has_request_context
from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import joinedload

from pycin import CINEMAS
from pycin.api import local_timestamp
from pycinwa import telemetry
from pycinwa.auth import database_engine
from pycinwa.database import Cinema, FetchState, Movie, RefreshJob, Screening, transaction
from pycinwa.models import models

BUDAPEST = ZoneInfo("Europe/Budapest")
REFRESH_INTERVAL = timedelta(minutes=15)
FAILED_JOB_COOLDOWN = timedelta(minutes=5)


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


def store_events(
    cinema: models.Cinema, day: date, events: list[models.Event],
    engine: Engine | None = None,
) -> None:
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
    with transaction(engine if engine is not None else database_engine()) as db:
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


def _cinemas_for(cinema_id: str | None) -> list[models.Cinema]:
    cinemas = [cinema for cinema in CINEMAS if cinema_id is None or str(cinema.id) == cinema_id]
    return cinemas


def _refresh_snapshot(
    day: date, cinemas: list[models.Cinema], enqueue: bool,
) -> dict:
    now = datetime.now(timezone.utc)
    cinema_ids = [str(cinema.id) for cinema in cinemas]
    entries = []
    with transaction(database_engine()) as db:
        states = {
            state.cinema_id: state
            for state in db.scalars(select(FetchState).where(
                FetchState.cinema_id.in_(cinema_ids), FetchState.local_date == day,
            ))
        } if cinema_ids else {}
        stale = []
        for cinema in cinemas:
            state = states.get(str(cinema.id))
            if state is None or now - state.last_success_at >= REFRESH_INTERVAL:
                stale.append(cinema)

        if enqueue:
            retry_before = now - FAILED_JOB_COOLDOWN
            for cinema in stale:
                statement = insert(RefreshJob).values(
                    cinema_id=str(cinema.id),
                    local_date=day, status="queued", attempts=0,
                    available_at=now, locked_until=None, lease_token=None,
                    last_error=None, updated_at=now,
                ).on_conflict_do_update(
                    index_elements=[RefreshJob.cinema_id, RefreshJob.local_date],
                    set_={
                        "status": "queued", "attempts": 0,
                        "available_at": now, "locked_until": None,
                        "lease_token": None, "last_error": None, "updated_at": now,
                    },
                    where=or_(
                        RefreshJob.status == "succeeded",
                        and_(
                            RefreshJob.status == "failed",
                            RefreshJob.updated_at <= retry_before,
                        ),
                    ),
                )
                db.execute(statement)

        jobs = {
            job.cinema_id: job
            for job in db.scalars(select(RefreshJob).where(
                RefreshJob.cinema_id.in_([str(cinema.id) for cinema in stale]),
                RefreshJob.local_date == day,
            ))
        } if stale else {}
        for cinema in stale:
            state = states.get(str(cinema.id))
            job = jobs.get(str(cinema.id))
            entries.append({
                "cinema": cinema.name,
                "status": job.status if job else ("queued" if enqueue else "missing"),
                "last_success": (
                    state.last_success_at.astimezone(BUDAPEST).isoformat()
                    if state else None
                ),
            })

    return {
        "date": day.isoformat(),
        "cinema_id": str(cinemas[0].id) if len(cinemas) == 1 else "",
        "entries": entries,
        "pending": any(item["status"] in ("queued", "running") for item in entries),
        "failed": any(item["status"] == "failed" for item in entries),
        "stale": any(item["last_success"] is not None for item in entries),
        "last_success": next(
            (item["last_success"] for item in entries if item["last_success"]),
            None,
        ),
    }


def refresh_status(day: date, cinema_id: str | None = None) -> dict:
    return _refresh_snapshot(day, _cinemas_for(cinema_id), enqueue=False)


def get_screenings(day: date, cinema_id: str | None = None) -> list[models.Event]:
    cinemas = _cinemas_for(cinema_id)
    refresh = _refresh_snapshot(day, cinemas, enqueue=True)
    if has_request_context():
        g.catalog_refresh = refresh
    if not refresh["entries"]:
        freshness = "fresh"
    else:
        freshness = "stale" if refresh["stale"] else "pending"
    telemetry.get().record_catalog_lookup(freshness)
    start, end = day_bounds(day)
    with transaction(database_engine()) as db:
        statement = select(Screening).options(
            joinedload(Screening.movie), joinedload(Screening.cinema),
        ).where(
            Screening.cinema_id.in_([str(cinema.id) for cinema in cinemas]),
            Screening.starts_at >= start, Screening.starts_at < end, Screening.is_current,
        ).order_by(Screening.starts_at, Screening.id)
        return [as_event(screening) for screening in db.scalars(statement)]
