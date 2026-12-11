"""PostgreSQL acceptance tests for the persistent refresh queue and worker."""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import func, select, update

from app import create_app
from pycin import CINEMAS
from pycin.api import UpstreamError
from pycin.pycin import Query
from pycinwa.database import FetchState, RefreshJob, transaction
from pycinwa.database.catalog import get_screenings
from pycinwa.models import models
from pycinwa.worker import MAX_ATTEMPTS, process_one_job
from tests.test_database import database, migrated_database

__all__ = ["database", "migrated_database"]
pytestmark = pytest.mark.integration
REFRESH_DATE = date(2026, 11, 7)


@pytest.fixture
def worker_catalog(migrated_database):
    app = create_app({
        "TESTING": True, "SECRET_KEY": "synthetic-worker-test-secret-at-least-32",
        "DATABASE_URL": migrated_database.url,
        "SESSION_COOKIE_SECURE": False,
    })
    cinema = CINEMAS[0]
    with app.app_context():
        assert get_screenings(REFRESH_DATE, str(cinema.id)) == []
        assert get_screenings(REFRESH_DATE, str(cinema.id)) == []
    yield app, migrated_database, cinema
    app.extensions["database"].dispose()


def event_for(cinema, external_id="worker-event"):
    return models.Event(
        external_id, "https://example.invalid/booking",
        models.Movie("worker-movie", "Worker Movie", 90, None, None, []),
        datetime(2026, 11, 7, 18),
        models.Cinema(str(cinema.id), cinema.name), False, [],
    )


def queued_job(engine):
    with transaction(engine) as db:
        return db.scalar(select(RefreshJob.id))


def test_refresh_requests_deduplicate_and_worker_persists_success(worker_catalog):
    app, engine, cinema = worker_catalog
    job_id = queued_job(engine)
    assert job_id is not None
    with transaction(engine) as db:
        job = db.get(RefreshJob, job_id)
        assert job.status == "queued" and job.attempts == 0
        assert db.scalar(select(func.count()).select_from(RefreshJob)) == 1

    event = event_for(cinema)
    with patch("pycinwa.worker.CINEMAS", [cinema]), \
            patch("pycinwa.worker.fetch_events", return_value=Query([event])):
        assert process_one_job(engine)

    with transaction(engine) as db:
        job = db.get(RefreshJob, job_id)
        assert job.status == "succeeded" and job.attempts == 1
        assert job.lease_token is None and job.locked_until is None
        state = db.get(FetchState, (str(cinema.id), REFRESH_DATE))
        assert state is not None and state.result_count == 1

    with app.app_context():
        assert len(get_screenings(REFRESH_DATE, str(cinema.id))) == 1
    with transaction(engine) as db:
        assert db.scalar(select(func.count()).select_from(RefreshJob)) == 1


def test_worker_retries_upstream_failures_and_stops_after_limit(worker_catalog):
    app, engine, cinema = worker_catalog
    job_id = queued_job(engine)
    assert job_id is not None
    failure = UpstreamError("synthetic upstream outage")
    with patch("pycinwa.worker.CINEMAS", [cinema]), \
            patch("pycinwa.worker.fetch_events", side_effect=failure):
        for attempt in range(1, MAX_ATTEMPTS + 1):
            with transaction(engine) as db:
                db.execute(update(RefreshJob).where(
                    RefreshJob.id == job_id,
                ).values(available_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
            assert process_one_job(engine)
            with transaction(engine) as db:
                current = db.get(RefreshJob, job_id)
                assert current.attempts == attempt
                assert current.last_error == "UpstreamError"
                assert current.status == ("failed" if attempt == MAX_ATTEMPTS else "queued")

    with app.app_context():
        get_screenings(REFRESH_DATE, str(cinema.id))
    with transaction(engine) as db:
        current = db.get(RefreshJob, job_id)
        assert current.status == "failed" and current.attempts == MAX_ATTEMPTS


def test_worker_reclaims_expired_lease(worker_catalog):
    _, engine, cinema = worker_catalog
    job_id = queued_job(engine)
    assert job_id is not None
    with transaction(engine) as db:
        db.execute(update(RefreshJob).where(
            RefreshJob.id == job_id,
        ).values(
            status="running", attempts=1,
            locked_until=datetime.now(timezone.utc) - timedelta(seconds=1),
            lease_token="expired-lease-token",
        ))
    event = event_for(cinema)
    with patch("pycinwa.worker.CINEMAS", [cinema]), \
            patch("pycinwa.worker.fetch_events", return_value=Query([event])):
        assert process_one_job(engine)
    with transaction(engine) as db:
        reclaimed = db.get(RefreshJob, job_id)
        assert reclaimed.status == "succeeded"
        assert reclaimed.attempts == 2
        assert reclaimed.lease_token is None
