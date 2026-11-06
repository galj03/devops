import argparse
import hashlib
import json
import re
import secrets
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash

from pycinwa.database import (
    Cinema, FetchState, Movie, Screening, User, WatchlistItem,
    create_database_engine, transaction,
)


def seed(session: Session, token: str) -> None:
    user = User(
        username="p2_" + token, username_normalized="p2_" + token,
        password_hash=generate_password_hash(secrets.token_hex(32)),
    )
    screening = Screening(
        external_id=token,
        cinema=Cinema(id=token, name="P2 synthetic cinema"),
        movie=Movie(
            id=token, name="P2 synthetic movie", length_minutes=90,
            attributes=["synthetic"],
        ),
        starts_at=datetime(2026, 11, 7, 17, tzinfo=timezone.utc),
        booking_link="https://example.invalid/p2", attributes=["synthetic"],
    )
    session.add_all([user, screening])
    session.flush()
    session.add_all([
        WatchlistItem(user=user, screening=screening),
        FetchState(
            cinema_id=token, local_date=date(2026, 11, 7),
            last_success_at=datetime(2026, 11, 6, 12, tzinfo=timezone.utc),
            result_count=1,
        ),
    ])


def fingerprint(session: Session, token: str) -> str:
    user = session.scalar(select(User).where(User.username_normalized == "p2_" + token))
    if user is None or len(user.watchlist_items) != 1:
        raise RuntimeError("P2 probe user or watchlist missing.")
    screening = user.watchlist_items[0].screening
    state = session.get(FetchState, (token, date(2026, 11, 7)))
    if state is None:
        raise RuntimeError("P2 probe fetch state missing.")
    records = [
        user, user.watchlist_items[0], screening, screening.cinema,
        screening.movie, state,
    ]
    payload = {
        record.__tablename__: {
            column.name: getattr(record, column.name)
            for column in record.__table__.columns
        }
        for record in records
    }
    serialized = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["seed", "check"])
    parser.add_argument("--token", required=True)
    arguments = parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{16}", arguments.token):
        parser.error("token must contain 16 lowercase hexadecimal characters")
    engine = create_database_engine()
    try:
        if arguments.operation == "seed":
            with transaction(engine) as session:
                seed(session, arguments.token)
        # A distinct engine/connection also proves that no ORM state is reused.
        engine.dispose()
        with transaction(engine) as session:
            result = fingerprint(session, arguments.token)
        print(json.dumps({"fingerprint": result}))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
