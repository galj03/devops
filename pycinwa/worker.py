"""Process Cinema City refresh jobs from the PostgreSQL queue."""

import argparse
import logging
import math
import os
import time
from dataclasses import dataclass
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from uuid import uuid4

from sqlalchemy import and_, or_, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from pycin import CINEMAS, fetch_events
from pycin.api import UpstreamError
from pycinwa import telemetry
from pycinwa.database import RefreshJob, create_database_engine, transaction
from pycinwa.database.catalog import store_events
from pycinwa.logs import configure_logging

MAX_ATTEMPTS = 5
LEASE_DURATION = timedelta(seconds=60)
MAX_RETRY_DELAY = 60
DEFAULT_POLL_INTERVAL = 1.0
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClaimedRefreshJob:
    id: int
    cinema_id: str
    local_date: date
    attempts: int
    lease_token: str


def claim_refresh_job(engine: Engine) -> ClaimedRefreshJob | None:
    now = datetime.now(timezone.utc)
    token = str(uuid4())
    with transaction(engine) as db:
        db.execute(update(RefreshJob).where(
            RefreshJob.status == "running",
            RefreshJob.locked_until <= now,
            RefreshJob.attempts >= MAX_ATTEMPTS,
        ).values(
            status="failed", locked_until=None, lease_token=None,
            last_error="WorkerLeaseExpired", updated_at=now,
        ))
        job = db.scalar(
            select(RefreshJob).where(
                RefreshJob.attempts < MAX_ATTEMPTS,
                or_(
                    and_(
                        RefreshJob.status == "queued",
                        RefreshJob.available_at <= now,
                    ),
                    and_(
                        RefreshJob.status == "running",
                        RefreshJob.locked_until <= now,
                    ),
                ),
            ).order_by(RefreshJob.available_at, RefreshJob.id)
            .with_for_update(skip_locked=True).limit(1)
        )
        if job is None:
            return None
        job.status = "running"
        job.attempts += 1
        job.locked_until = now + LEASE_DURATION
        job.lease_token = token
        job.updated_at = now
        return ClaimedRefreshJob(
            job.id, job.cinema_id, job.local_date, job.attempts, token,
        )


def _finish_success(engine: Engine, job: ClaimedRefreshJob) -> None:
    with transaction(engine) as db:
        result = db.execute(update(RefreshJob).where(
            RefreshJob.id == job.id,
            RefreshJob.status == "running",
            RefreshJob.lease_token == job.lease_token,
        ).values(
            status="succeeded", locked_until=None, lease_token=None,
            last_error=None, updated_at=datetime.now(timezone.utc),
        ))
        if result.rowcount != 1:
            raise RuntimeError("Refresh job lease was lost before completion.")


def _finish_failure(engine: Engine, job: ClaimedRefreshJob, error: Exception) -> None:
    now = datetime.now(timezone.utc)
    terminal = job.attempts >= MAX_ATTEMPTS
    retry_delay = min(2 ** (job.attempts - 1), MAX_RETRY_DELAY)
    with transaction(engine) as db:
        result = db.execute(update(RefreshJob).where(
            RefreshJob.id == job.id,
            RefreshJob.status == "running",
            RefreshJob.lease_token == job.lease_token,
        ).values(
            status="failed" if terminal else "queued",
            available_at=now + timedelta(seconds=retry_delay),
            locked_until=None, lease_token=None,
            last_error=type(error).__name__, updated_at=now,
        ))
        if result.rowcount != 1:
            logger.warning("Refresh job lease lost while recording failure: job_id=%d.", job.id)
            return
    telemetry.get().record_refresh_job("failed" if terminal else "retry")
    if isinstance(error, SQLAlchemyError):
        telemetry.get().record_database_error("worker")
    logger.warning(
        "Cinema refresh failed: job_id=%d cinema=%s day=%s attempt=%d terminal=%s error=%s.",
        job.id, job.cinema_id, job.local_date, job.attempts, terminal,
        type(error).__name__,
    )


def _fetch_timed(job: ClaimedRefreshJob, cinema) -> list:
    started = time.perf_counter()
    try:
        events = list(fetch_events(
            [datetime.combine(job.local_date, datetime_time.min)], [cinema],
        ).select())
    except (UpstreamError, ValueError):
        telemetry.get().record_external_fetch("error", time.perf_counter() - started)
        raise
    telemetry.get().record_external_fetch("success", time.perf_counter() - started)
    return events


def process_one_job(engine: Engine) -> bool:
    job = claim_refresh_job(engine)
    if job is None:
        return False
    try:
        # TODO: this may be extended later on to support multiple cinemas in one job, but for now we only support one cinema and one day per job.
        cinema = next(
            (item for item in CINEMAS if str(item.id) == job.cinema_id),
            None,
        )
        if cinema is None and job.cinema_id is not None:
            raise ValueError("Refresh job references an unknown cinema.")
        events = _fetch_timed(job, cinema)
        store_events(cinema, job.local_date, events, engine=engine)
    except (UpstreamError, SQLAlchemyError, ValueError) as exc:
        _finish_failure(engine, job, exc)
        return True
    _finish_success(engine, job)
    telemetry.get().record_refresh_job("succeeded")
    logger.info(
        "Cinema refresh completed: job_id=%d cinema=%s day=%s.",
        job.id, job.cinema_id, job.local_date,
    )
    return True


def run_worker(engine: Engine, poll_interval: float = DEFAULT_POLL_INTERVAL) -> None:
    if not math.isfinite(poll_interval) or poll_interval <= 0:
        raise ValueError("Worker poll interval must be finite and positive.")
    while True:
        if not process_one_job(engine):
            time.sleep(poll_interval)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--once", action="store_true",
        help="Process at most one available job and exit.",
    )
    args = parser.parse_args()
    poll_interval = float(os.environ.get("WORKER_POLL_INTERVAL", DEFAULT_POLL_INTERVAL))
    if not math.isfinite(poll_interval) or poll_interval <= 0:
        raise ValueError("WORKER_POLL_INTERVAL must be finite and positive.")
    engine = create_database_engine()
    telemetry.configure_from_env("pycinwa-worker")
    try:
        if args.once:
            process_one_job(engine)
        else:
            run_worker(engine, poll_interval)
    finally:
        engine.dispose()
        telemetry.shutdown()


if __name__ == "__main__":
    configure_logging("pycinwa-worker")
    main()
