from datetime import date, datetime
from unittest.mock import Mock, patch

import pytest

from pycin import CINEMAS
from pycin.api import UpstreamError
from pycin.pycin import Query
from pycinwa.models.models import Event, Movie
from pycinwa.worker import ClaimedRefreshJob, process_one_job, run_worker


def claimed_job():
    return ClaimedRefreshJob(
        1, str(CINEMAS[0].id), date(2026, 11, 7), 1, "lease-token",
    )


def test_worker_fetches_and_persists_a_claimed_job():
    job = claimed_job()
    movie = Movie("movie-1", "Test Movie", 90, None, None, [])
    event = Event(
        "event-1", "https://example.invalid/booking", movie,
        datetime(2026, 11, 7, 18), CINEMAS[0], False, [],
    )
    engine = Mock()
    with patch("pycinwa.worker.claim_refresh_job", return_value=job), \
            patch("pycinwa.worker.fetch_events", return_value=Query([event])) as fetch, \
            patch("pycinwa.worker.store_events") as persist, \
            patch("pycinwa.worker._finish_success") as finish:
        assert process_one_job(engine)
    fetch.assert_called_once()
    assert fetch.call_args.args[0][0].date() == job.local_date
    assert fetch.call_args.args[1] == [CINEMAS[0]]
    persist.assert_called_once_with(CINEMAS[0], job.local_date, [event], engine=engine)
    finish.assert_called_once_with(engine, job)


def test_worker_records_upstream_failure_for_retry():
    job = claimed_job()
    engine = Mock()
    failure = UpstreamError("synthetic upstream failure")
    with patch("pycinwa.worker.claim_refresh_job", return_value=job), \
            patch("pycinwa.worker.fetch_events", side_effect=failure), \
            patch("pycinwa.worker.store_events") as persist, \
            patch("pycinwa.worker._finish_failure") as finish, \
            patch("pycinwa.worker._finish_success") as success:
        assert process_one_job(engine)
    persist.assert_not_called()
    finish.assert_called_once_with(engine, job, failure)
    success.assert_not_called()


def test_worker_rejects_nonpositive_poll_interval():
    with patch("pycinwa.worker.process_one_job", return_value=False) as process, \
            pytest.raises(ValueError, match="positive"):
        run_worker(Mock(), 0)
    process.assert_not_called()


def test_worker_returns_idle_when_queue_is_empty():
    with patch("pycinwa.worker.claim_refresh_job", return_value=None):
        assert not process_one_job(Mock())
