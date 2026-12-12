from datetime import datetime, timedelta, timezone
from io import BytesIO

from flask import current_app, g, send_file
from icalendar import Calendar, Event
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload
from werkzeug.exceptions import NotFound, UnprocessableEntity

from pycinwa import telemetry
from pycinwa.auth import database_engine
from pycinwa.database import Screening, WatchlistItem, transaction
from pycinwa.database.catalog import as_event
from pycin.api import local_timestamp


class WatchlistController:
    def __init__(self):
        self.user_id = g.user["id"]

    def get_all(self):
        with transaction(database_engine()) as db:
            statement = select(Screening).join(WatchlistItem).where(
                WatchlistItem.user_id == self.user_id,
            ).options(
                joinedload(Screening.movie), joinedload(Screening.cinema),
            ).order_by(Screening.starts_at, Screening.id)
            return [as_event(screening) for screening in db.scalars(statement)]

    def add_to_list(self, screening_id: int) -> None:
        with transaction(database_engine()) as db:
            if db.get(Screening, screening_id) is None:
                raise NotFound("This screening does not exist. Your watchlist is unchanged.")
            db.execute(insert(WatchlistItem).values(
                user_id=self.user_id, screening_id=screening_id,
            ).on_conflict_do_nothing(
                index_elements=[WatchlistItem.user_id, WatchlistItem.screening_id],
            ))

    def remove_from_list(self, screening_id: int) -> None:
        with transaction(database_engine()) as db:
            removed = db.scalar(delete(WatchlistItem).where(
                WatchlistItem.user_id == self.user_id,
                WatchlistItem.screening_id == screening_id,
            ).returning(WatchlistItem.screening_id))
            if removed is None:
                raise NotFound("This screening is not in your watchlist. Your watchlist is unchanged.")

    def reset(self) -> None:
        with transaction(database_engine()) as db:
            db.execute(delete(WatchlistItem).where(WatchlistItem.user_id == self.user_id))

    def export(self):
        outcome = "error"
        try:
            response = self._export()
            outcome = "success"
            return response
        except UnprocessableEntity:
            outcome = "rejected"
            raise
        finally:
            telemetry.get().record_export(outcome)

    def _export(self):
        cal = Calendar()
        cal.add("prodid", "-//Movies to watch//pycinwa//")
        cal.add("version", "2.0")
        for event in self.get_all():
            if type(event.movie.length) is not int or not 0 < event.movie.length <= 2147483647:
                current_app.logger.warning("ICS export rejected: invalid saved movie duration.")
                raise UnprocessableEntity("A saved movie has an invalid duration. Export was not created.")
            calendar_event = Event()
            calendar_event.add("summary", event.movie.name)
            try:
                starts_at = local_timestamp(event.date).astimezone(timezone.utc)
                ends_at = starts_at + timedelta(minutes=event.movie.length)
            except (ValueError, OverflowError) as exc:
                current_app.logger.warning("ICS export rejected: invalid saved screening time.")
                raise UnprocessableEntity("A saved screening has an invalid time. Export was not created.") from exc
            calendar_event.add("dtstart", starts_at)
            calendar_event.add("dtend", ends_at)
            calendar_event.add("dtstamp", datetime.now(timezone.utc))
            calendar_event.add("uid", f"screening-{event.id}@pycinwa")
            cal.add_component(calendar_event)
        response = send_file(
            BytesIO(cal.to_ical()), mimetype="text/calendar",
            as_attachment=True, download_name="watchlist.ics", max_age=0,
        )
        response.headers["Cache-Control"] = "private, no-store"
        return response
