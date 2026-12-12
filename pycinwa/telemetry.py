"""OpenTelemetry metrics for the web and worker processes (development plan 8.3).

Metric attributes are deliberately low-cardinality: route templates and fixed
outcome names, never raw URLs, user names, screening IDs, cookies or request IDs.
Without ``OTEL_EXPORTER_OTLP_ENDPOINT`` the instruments exist but nothing is
exported, so tests and native development need no collector.
"""

import os
import socket
from threading import Lock

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource

# 1.0 is the watchlist latency SLO boundary and must stay an exact bucket edge.
HTTP_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
EXTERNAL_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
KNOWN_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
DEFAULT_EXPORT_INTERVAL_MS = 5000


class Telemetry:
    def __init__(self, readers: tuple[MetricReader, ...] = (), resource: Resource | None = None):
        self.provider = MeterProvider(metric_readers=list(readers), resource=resource or Resource.create({}))
        meter = self.provider.get_meter("pycinwa")
        self._http = meter.create_histogram(
            "http.server.request.duration", unit="s",
            description="Duration of HTTP server requests, excluding health checks.",
            explicit_bucket_boundaries_advisory=HTTP_BUCKETS,
        )
        self._catalog = meter.create_counter(
            "pycinwa.catalog.lookups", unit="{lookup}",
            description="Screening lookups by data freshness (fresh, stale or pending).",
        )
        self._database = meter.create_counter(
            "pycinwa.database.errors", unit="{error}",
            description="Failed database operations by source (request, readiness or worker).",
        )
        self._exports = meter.create_counter(
            "pycinwa.watchlist.exports", unit="{export}",
            description="ICS export attempts by outcome (success, rejected or error).",
        )
        self._fetches = meter.create_counter(
            "pycinwa.external_api.fetches", unit="{fetch}",
            description="Cinema City fetches made by the worker, by outcome (success or error).",
        )
        self._fetch_duration = meter.create_histogram(
            "pycinwa.external_api.fetch.duration", unit="s",
            description="Duration of one Cinema City cinema/day fetch including its retry.",
            explicit_bucket_boundaries_advisory=EXTERNAL_BUCKETS,
        )
        self._jobs = meter.create_counter(
            "pycinwa.refresh.jobs", unit="{job}",
            description="Finished refresh job attempts by outcome (succeeded, retry or failed).",
        )
        # A zero is real data: starting every outcome series at 0 keeps error counters visible
        # (and keeps the process' target_info exported) before the first event happens.
        for freshness in ("fresh", "stale", "pending"):
            self._catalog.add(0, {"freshness": freshness})
        for source in ("request", "readiness", "worker"):
            self._database.add(0, {"source": source})
        for outcome in ("success", "rejected", "error"):
            self._exports.add(0, {"outcome": outcome})
        for outcome in ("success", "error"):
            self._fetches.add(0, {"outcome": outcome})
        for outcome in ("succeeded", "retry", "failed"):
            self._jobs.add(0, {"outcome": outcome})

    def record_request(self, method: str, route: str, status: int, seconds: float) -> None:
        self._http.record(seconds, {
            "http.request.method": method if method in KNOWN_METHODS else "_OTHER",
            "http.route": route,
            "http.response.status_code": status,
        })

    def record_catalog_lookup(self, freshness: str) -> None:
        self._catalog.add(1, {"freshness": freshness})

    def record_database_error(self, source: str) -> None:
        self._database.add(1, {"source": source})

    def record_export(self, outcome: str) -> None:
        self._exports.add(1, {"outcome": outcome})

    def record_external_fetch(self, outcome: str, seconds: float) -> None:
        self._fetches.add(1, {"outcome": outcome})
        self._fetch_duration.record(seconds, {"outcome": outcome})

    def record_refresh_job(self, outcome: str) -> None:
        self._jobs.add(1, {"outcome": outcome})

    def shutdown(self) -> None:
        self.provider.shutdown()


_lock = Lock()
_current: Telemetry | None = None
_configured = False


def get() -> Telemetry:
    global _current
    with _lock:
        if _current is None:
            _current = Telemetry()
        return _current


def configure(
    service_name: str, readers: tuple[MetricReader, ...] = (), *, force: bool = False,
) -> Telemetry:
    """Install the process-wide telemetry; a second call is ignored unless forced."""
    global _current, _configured
    with _lock:
        if _configured and not force:
            return _current
        if _current is not None:
            _current.shutdown()
        resource = Resource.create({
            "service.name": service_name,
            "service.version": os.environ.get("APP_VERSION", "development"),
            "service.instance.id": f"{socket.gethostname()}-{os.getpid()}",
            "deployment.environment.name": os.environ.get("DEPLOYMENT_ENVIRONMENT", "local"),
        })
        _current = Telemetry(readers, resource)
        _configured = True
        return _current


def configure_from_env(service_name: str) -> Telemetry:
    readers: tuple[MetricReader, ...] = ()
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or os.environ.get("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        interval = int(os.environ.get("OTEL_METRIC_EXPORT_INTERVAL", DEFAULT_EXPORT_INTERVAL_MS))
        readers = (PeriodicExportingMetricReader(
            OTLPMetricExporter(timeout=3), export_interval_millis=interval, export_timeout_millis=3000,
        ),)
    return configure(service_name, readers)


def shutdown() -> None:
    global _current, _configured
    with _lock:
        if _current is not None:
            _current.shutdown()
        _current = None
        _configured = False
