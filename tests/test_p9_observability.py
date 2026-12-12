"""P9 offline checks: telemetry behavior, log hygiene and consistency of the observability configuration."""

import json
import logging
import re
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import yaml
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from sqlalchemy.exc import SQLAlchemyError

from pycin import CINEMAS
from pycin.api import UpstreamError
from pycinwa import telemetry
from pycinwa.auth import AUTH_ATTEMPTS
from pycinwa.database.catalog import get_screenings
from pycinwa.logs import JsonFormatter, new_request_id
from pycinwa.worker import ClaimedRefreshJob, process_one_job

ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((ROOT / "policy" / "slo.json").read_text(encoding="utf-8"))
RULES = yaml.safe_load((ROOT / "observability" / "rules.yml").read_text(encoding="utf-8"))
DASHBOARD = json.loads((ROOT / "observability" / "grafana" / "dashboards" / "pycinwa-overview.json").read_text(encoding="utf-8"))
OVERLAY = yaml.safe_load((ROOT / "compose.observability.yaml").read_text(encoding="utf-8"))
EXPRESSIONS = {rule.get("record") or rule["alert"]: rule for group in RULES["groups"] for rule in group["rules"]}


@pytest.fixture
def metrics():
    reader = InMemoryMetricReader()
    telemetry.configure("pycinwa-test", (reader,), force=True)
    yield reader
    telemetry.shutdown()


def collected(reader):
    data = reader.get_metrics_data()
    return {
        metric.name: metric.data.data_points
        for resource in (data.resource_metrics if data else [])
        for scope in resource.scope_metrics for metric in scope.metrics
    }


def counted(reader, name, **attributes):
    return sum(
        getattr(point, "value", None) if hasattr(point, "value") else point.count
        for point in collected(reader).get(name, [])
        if all(point.attributes.get(key) == value for key, value in attributes.items())
    )


def test_requests_are_recorded_by_route_template_and_health_is_excluded(metrics, web, sign_in):
    app, client, _ = web
    client.get("/health/live")
    client.get("/no-such-page-4711")
    client.get("/watchlist/")
    sign_in(client)
    client.get("/watchlist/")
    points = collected(metrics)["http.server.request.duration"]
    seen = {(p.attributes["http.route"], p.attributes["http.response.status_code"]) for p in points}
    assert seen == {("unmatched", 404), ("/watchlist/", 302), ("/watchlist/", 200)}
    assert all(set(p.attributes) == {"http.request.method", "http.route", "http.response.status_code"} for p in points)


def test_request_id_is_echoed_when_well_formed_and_replaced_otherwise(web):
    _, client, _ = web
    assert client.get("/health/live", headers={"X-Request-ID": "caller-id-12345"}).headers["X-Request-ID"] == "caller-id-12345"
    for hostile in ("short", "has space in it 12345", "x" * 65, "line\\nbreak-12345", "<script>alert(1)</script>"):
        generated = client.get("/health/live", headers={"X-Request-ID": hostile}).headers["X-Request-ID"]
        assert re.fullmatch(r"[0-9a-f]{32}", generated), hostile
    assert new_request_id(None) != new_request_id(None)


def test_access_event_has_route_status_duration_and_request_id_but_no_query_or_identity(web, caplog, sign_in):
    _, client, _ = web
    sign_in(client)
    caplog.set_level(logging.INFO, logger="pycinwa.access")
    client.get("/watchlist/?token=secret-value&next=/private", headers={"X-Request-ID": "corr-id-12345678"})
    record = next(item for item in caplog.records if item.name == "pycinwa.access")
    line = JsonFormatter("pycinwa-web").format(record)
    entry = json.loads(line)
    assert entry["event"] == "http_request_completed" and entry["route"] == "/watchlist/" and entry["status"] == 200
    assert entry["service"] == "pycinwa-web" and entry["duration_ms"] >= 0
    assert "secret-value" not in line and "User1" not in line and "session" not in line


def test_json_formatter_records_the_request_id_and_only_the_exception_class(web):
    app, _, _ = web
    with app.test_request_context("/x"):
        from flask import g
        g.request_id = "corr-id-12345678"
        try:
            raise RuntimeError("password=hunter2")
        except RuntimeError:
            import sys
            record = logging.LogRecord("t", logging.ERROR, __file__, 1, "Failed (%s).", ("RuntimeError",), sys.exc_info())
        entry = json.loads(JsonFormatter("pycinwa-web").format(record))
    assert entry["request_id"] == "corr-id-12345678" and entry["exception"] == "RuntimeError"
    assert "hunter2" not in json.dumps(entry)


def test_export_outcomes_are_counted(metrics, web, sign_in, post_form):
    _, client, store = web
    sign_in(client)
    assert post_form(client, "/watchlist/export").status_code == 200
    store.items.add((1, 1))
    store.screenings[1].movie.length_minutes = 0
    assert post_form(client, "/watchlist/export").status_code == 422
    assert counted(metrics, "pycinwa.watchlist.exports", outcome="success") == 1
    assert counted(metrics, "pycinwa.watchlist.exports", outcome="rejected") == 1
    assert counted(metrics, "pycinwa.watchlist.exports", outcome="error") == 0


def test_database_failures_are_counted_and_answered_with_503(metrics, web):
    app, client, _ = web

    def broken():
        raise SQLAlchemyError("connection lost")

    app.add_url_rule("/p9-broken", "p9_broken", broken)
    assert client.get("/p9-broken").status_code == 503
    assert counted(metrics, "pycinwa.database.errors", source="request") == 1
    assert counted(metrics, "http.server.request.duration") == 1


def test_catalog_lookups_are_classified_by_freshness(metrics):
    @contextmanager
    def transaction(_engine):
        yield Mock(scalars=Mock(return_value=[]))

    entry = {"cinema": "x", "status": "queued", "last_success": None}
    cases = (({"entries": []}, "fresh"), ({"entries": [entry], "stale": True}, "stale"), ({"entries": [entry], "stale": False}, "pending"))
    for snapshot, expected in cases:
        with patch("pycinwa.database.catalog._refresh_snapshot", return_value=snapshot), \
                patch("pycinwa.database.catalog.transaction", transaction), patch("pycinwa.database.catalog.database_engine"):
            get_screenings(date(2026, 11, 7))
        assert counted(metrics, "pycinwa.catalog.lookups", freshness=expected) == 1


def test_worker_records_fetch_outcome_duration_and_job_result(metrics):
    job = ClaimedRefreshJob(1, str(CINEMAS[0].id), date(2026, 11, 7), 1, "lease")
    from pycin.pycin import Query
    with patch("pycinwa.worker.claim_refresh_job", return_value=job), \
            patch("pycinwa.worker.fetch_events", return_value=Query([])), patch("pycinwa.worker.store_events"), \
            patch("pycinwa.worker._finish_success"):
        process_one_job(Mock())
    with patch("pycinwa.worker.claim_refresh_job", return_value=job), \
            patch("pycinwa.worker.fetch_events", side_effect=UpstreamError("down")), patch("pycinwa.worker._finish_failure"):
        process_one_job(Mock())
    assert counted(metrics, "pycinwa.external_api.fetches", outcome="success") == 1
    assert counted(metrics, "pycinwa.external_api.fetches", outcome="error") == 1
    assert counted(metrics, "pycinwa.external_api.fetch.duration") == 2
    assert counted(metrics, "pycinwa.refresh.jobs", outcome="succeeded") == 1


def test_error_counters_start_at_zero_so_that_no_errors_is_visible_data(metrics):
    points = collected(metrics)
    assert {p.attributes["source"] for p in points["pycinwa.database.errors"]} == {"request", "readiness", "worker"}
    assert all(p.value == 0 for p in points["pycinwa.database.errors"])


def test_unconfigured_telemetry_records_without_an_exporter():
    telemetry.shutdown()
    telemetry.get().record_request("GET", "/x", 200, 0.01)
    telemetry.shutdown()


# --- configuration consistency -------------------------------------------------------------------


def expression(name):
    return EXPRESSIONS[name]["expr"]


def test_rule_windows_routes_and_thresholds_follow_the_policy():
    window = f"[{POLICY['measurement']['rate_window_seconds']}s]"
    for name, rule in EXPRESSIONS.items():
        if "record" in rule:
            assert re.findall(r"\[\d+s\]", rule["expr"]) and set(re.findall(r"\[\d+s\]", rule["expr"])) == {window}, name
    for group in ("watchlist", "search"):
        routes = "|".join(POLICY["slis"][group]["routes"])
        for suffix in ("request_rate", "error_ratio", "latency_p95_seconds"):
            assert f'http_route=~"{routes}"' in expression(f"pycinwa:{group}_{suffix}")
        sli = POLICY["slis"][group]
        assert f'http_response_status_code=~"{sli["eligible_status"]}"' in expression(f"pycinwa:{group}_request_rate")
        assert f'http_response_status_code=~"{sli["good_status"]}"' in expression(f"pycinwa:{group}_latency_p95_seconds")
        capital = group.capitalize()
        assert float(re.search(r"> ([0-9.]+)\)", expression(f"{capital}AvailabilityBelowSLO")).group(1)) == pytest.approx(
            1 - sli["availability_objective"])
        assert float(re.search(r"seconds > ([0-9.]+)\)", expression(f"{capital}LatencyAboveSLO")).group(1)) == sli[
            "latency_p95_objective_seconds"]
        for alert in (f"{capital}AvailabilityBelowSLO", f"{capital}LatencyAboveSLO"):
            assert f"> {POLICY['alerts']['min_request_rate_per_second']})" in expression(alert)
            assert EXPRESSIONS[alert]["for"] == f"{POLICY['alerts']['for_seconds']}s"
    external = POLICY["slis"]["external_api"]
    assert float(re.search(r"> ([0-9.]+)\)", expression("ExternalApiFailing")).group(1)) == pytest.approx(1 - external["success_objective"])


def test_latency_objective_is_an_exact_histogram_bucket_edge():
    assert POLICY["measurement"]["latency_bucket_edge_seconds"] in telemetry.HTTP_BUCKETS
    assert all(item["latency_p95_objective_seconds"] <= POLICY["measurement"]["latency_bucket_edge_seconds"]
               for item in (POLICY["slis"]["watchlist"], POLICY["slis"]["search"]))
    assert POLICY["slis"]["external_api"]["fetch_p95_objective_seconds"] in telemetry.EXTERNAL_BUCKETS


def test_intervals_match_between_prometheus_compose_and_policy():
    prometheus = yaml.safe_load((ROOT / "observability" / "prometheus.yml").read_text(encoding="utf-8"))
    assert prometheus["global"]["scrape_interval"] == f"{POLICY['measurement']['scrape_interval_seconds']}s"
    environment = OVERLAY["x-otel-environment"]
    assert int(environment["OTEL_METRIC_EXPORT_INTERVAL"]) == POLICY["measurement"]["export_interval_seconds"] * 1000
    assert prometheus["scrape_configs"][0]["honor_labels"] is True


def test_load_profile_respects_the_authentication_throttle_and_the_documented_mix():
    load = POLICY["load"]
    assert load["accounts"] + 2 <= AUTH_ATTEMPTS
    assert set(load["mix"]) == {"watchlist", "export", "search", "modify"} and sum(load["mix"].values()) == 100
    assert load["peak"]["virtual_users"] > load["baseline"]["virtual_users"]


def prom_names(reader_points):
    names = set()
    for name, points in reader_points.items():
        base = name.replace(".", "_")
        if name == "http.server.request.duration" or name.endswith(".duration"):
            names |= {f"{base}_seconds_{suffix}" for suffix in ("bucket", "count", "sum")}
        else:
            names.add(f"{base}_total")
    return names


def test_dashboard_uses_only_recorded_rules_and_exported_metrics(metrics):
    telemetry.get().record_request("GET", "/x", 200, 0.1)
    telemetry.get().record_external_fetch("success", 0.1)
    exported = prom_names(collected(metrics)) | {"up", "ALERTS"}
    recorded = {name for name, rule in EXPRESSIONS.items() if "record" in rule}
    datasource = yaml.safe_load((ROOT / "observability/grafana/provisioning/datasources/prometheus.yml").read_text(encoding="utf-8"))
    uid = datasource["datasources"][0]["uid"]
    assert DASHBOARD["uid"] == "pycinwa-overview" and DASHBOARD["editable"] is False
    seen = set()
    for panel in DASHBOARD["panels"]:
        assert panel["datasource"]["uid"] == uid
        for query in panel["targets"]:
            assert query["datasource"]["uid"] == uid
            for rule in re.findall(r"pycinwa:[a-z0-9_]+", query["expr"]):
                assert rule in recorded, (panel["title"], rule)
            names = set(re.findall(r"\b(?:http_server_[a-z_]+|pycinwa_[a-z_]+|up|ALERTS)\b", query["expr"]))
            for name in names:
                assert name in exported, (panel["title"], name)
                seen.add(name)
    assert {"http_server_request_duration_seconds_count", "pycinwa_external_api_fetches_total",
            "pycinwa_catalog_lookups_total", "pycinwa_database_errors_total"} <= seen


def test_every_alert_and_sli_in_the_plan_has_a_rule():
    assert {"WatchlistAvailabilityBelowSLO", "WatchlistLatencyAboveSLO", "SearchAvailabilityBelowSLO",
            "SearchLatencyAboveSLO", "ExternalApiFailing", "DatabaseErrors", "ExportFailures",
            "TelemetryMissing"} <= set(EXPRESSIONS)
    for name, rule in EXPRESSIONS.items():
        if "alert" in rule:
            assert rule["labels"]["severity"] in ("warning", "critical") and rule["annotations"]["summary"], name


def test_overlay_pins_images_publishes_only_loopback_ports_and_requires_the_grafana_secret():
    services = OVERLAY["services"]
    for name in ("otel-collector", "prometheus", "grafana"):
        assert re.search(r"@sha256:[0-9a-f]{64}$", services[name]["image"]), name
        assert services[name]["read_only"] is True and services[name]["cap_drop"] == ["ALL"], name
        assert services[name]["security_opt"] == ["no-new-privileges:true"], name
    assert "ports" not in services["otel-collector"], "The OTLP receiver must stay on the internal network."
    for name in ("prometheus", "grafana"):
        assert all(port["host_ip"] == "127.0.0.1" for port in services[name]["ports"]), name
    assert services["grafana"]["environment"]["GF_SECURITY_ADMIN_PASSWORD"].startswith("${GRAFANA_ADMIN_PASSWORD:?")
    assert OVERLAY["networks"]["telemetry"]["internal"] is True


def test_no_literal_secret_in_observability_files():
    pattern = re.compile(r"(password|secret|token)\s*[:=]\s*[\"']?[A-Za-z0-9]{8,}", re.IGNORECASE)
    for path in [ROOT / "compose.observability.yaml", *(ROOT / "observability").rglob("*")]:
        if path.is_file():
            assert not pattern.search(path.read_text(encoding="utf-8")), path
    assert re.search(r"^GRAFANA_ADMIN_PASSWORD=$", (ROOT / ".env.example").read_text(encoding="utf-8"), re.MULTILINE)
