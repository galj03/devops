from datetime import datetime, timedelta

from flask import Blueprint, abort, g, jsonify, redirect, render_template, request

from pycin import CINEMAS
from pycin.pycin import DATE_FORMAT
from pycinwa.auth import login_required, safe_next
from pycinwa.database.catalog import BUDAPEST, get_screenings, refresh_status
from pycinwa.watchlist.controller import WatchlistController

main = Blueprint("main", __name__, static_folder="static",
                 template_folder="templates", url_prefix="/main")


@main.get("/")
def load_main():
    day, cinema_id = _catalog_query(request.args)
    result = apply_filters(get_screenings(day, cinema_id), request.args)
    watchlist_ids = [event.id for event in WatchlistController().get_all()] if g.user else []
    return render_template(
        "index.html", fetched_data=result, fetched_cinemas=CINEMAS,
        watchlist_ids=watchlist_ids, catalog_refresh=g.get("catalog_refresh", {"entries": []}),
    )


@main.get("/api/refresh-status")
def load_refresh_status():
    day, cinema_id = _catalog_query(request.args)
    response = jsonify(refresh_status(day, cinema_id))
    response.headers["Cache-Control"] = "no-store"
    return response


def _catalog_query(args):
    day = (datetime.now(BUDAPEST) + timedelta(days=1)).date()
    try:
        if args.get("date"):
            day = datetime.strptime(args["date"], DATE_FORMAT).date()
            if day.isoformat() != args["date"] or day == datetime.max.date():
                raise ValueError("Invalid date")
        if args.get("max_length") and int(args["max_length"]) <= 0:
            raise ValueError("Nonpositive duration")
        cinema_id = args.get("cinemas") if not args.get("allCinemas") else None
        if cinema_id and cinema_id not in {str(cinema.id) for cinema in CINEMAS}:
            raise ValueError("Unknown cinema")
    except ValueError:
        abort(400, description="Enter a valid date, positive movie length and an available cinema.")
    return day, cinema_id or None


@main.post("/api/remove-from-watchlist/<int:event_id>")
@login_required
def remove_from_watchlist(event_id: int):
    WatchlistController().remove_from_list(event_id)
    return redirect(safe_next(request.form.get("next")))


@main.post("/api/add-to-watchlist/<int:event_id>")
@login_required
def add_to_watchlist(event_id: int):
    WatchlistController().add_to_list(event_id)
    return redirect(safe_next(request.form.get("next")))


def apply_filters(events, args: dict):
    if args.get("title"):
        name = args["title"].lower()
        events = [event for event in events if name in event.movie.name.lower()]
    if args.get("max_length"):
        maximum = int(args["max_length"])
        events = [event for event in events if event.movie.length <= maximum]
    if not args.get("allCinemas") and args.get("cinemas"):
        events = [event for event in events if str(event.cinema.id) == args["cinemas"]]
    return events
