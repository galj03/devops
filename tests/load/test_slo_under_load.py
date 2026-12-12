"""P9 load and SLO checks (L1-L10): do the plan 8.3 objectives still hold under load, and does
the observability stack see it?  Opt-in: ``P9_RUN_LOAD=1 python -m pytest tests/load -m load``.

Every assertion is made twice where possible: from the client's own measurements and from the
server-side OpenTelemetry/Prometheus data, so neither side vouches for itself.
"""

import json
import re
import time
from pathlib import Path

import pytest
import requests

from tests.load import loadgen
from tests.load.conftest import POLICY, ROOT

pytestmark = pytest.mark.load
SLO_ALERTS = {
    "WatchlistAvailabilityBelowSLO", "WatchlistLatencyAboveSLO", "SearchAvailabilityBelowSLO",
    "SearchLatencyAboveSLO", "DatabaseErrors", "ExportFailures", "TelemetryMissing",
}
GROUP_KINDS = {"watchlist": loadgen.WATCHLIST_KINDS, "search": loadgen.SEARCH_KINDS}


def assert_within_objectives(result, group):
    objective = POLICY["slis"][group]
    for source in ("client", "server"):
        data = getattr(result, source)[group]
        assert data["eligible"] > 20, f"{result.name}/{group}/{source}: too few eligible requests: {data}"
        assert data["availability"] >= objective["availability_objective"], (
            f"{result.name}/{group}/{source} availability {data['availability']:.4f} < "
            f"{objective['availability_objective']}: {data}")
        assert data["p95_seconds"] <= objective["latency_p95_objective_seconds"], (
            f"{result.name}/{group}/{source} p95 {data['p95_seconds']:.3f}s > "
            f"{objective['latency_p95_objective_seconds']}s: {data}")


def test_l1_baseline_load_meets_both_slos(scenario):
    for group in GROUP_KINDS:
        assert_within_objectives(scenario.results["baseline"], group)


def test_l2_peak_load_meets_both_slos_and_server_sees_every_request(scenario):
    result = scenario.results["peak"]
    for group, kinds in GROUP_KINDS.items():
        assert_within_objectives(result, group)
        sent = result.client[group]["requests"]
        seen = result.server[group]["requests"]
        tolerance = POLICY["load"]["server_client_count_tolerance"]
        assert sent > 100, f"The peak phase produced too little {group} traffic: {sent}"
        assert abs(sent - seen) <= tolerance * sent, (
            f"{group}: client sent {sent} requests but the telemetry pipeline counted {seen}.")
    failures = [item for item in result.samples if item.status == 0 or item.status >= 500]
    assert not failures, f"Peak load produced {len(failures)} transport/5xx failures, e.g. {failures[:3]}"


def test_l3_recording_rules_agree_and_no_slo_alert_fires_under_normal_load(scenario):
    for name in ("baseline", "peak"):
        result = scenario.results[name]
        for group in GROUP_KINDS:
            objective = POLICY["slis"][group]
            rate = result.rules[f"pycinwa:{group}_request_rate"]
            ratio = result.rules[f"pycinwa:{group}_error_ratio"]
            p95 = result.rules[f"pycinwa:{group}_latency_p95_seconds"]
            assert rate is not None and rate > 0, f"{name}: no {group} request rate recorded."
            assert ratio is not None and ratio <= 1 - objective["availability_objective"], f"{name}: {group} ratio {ratio}"
            assert p95 is not None and p95 <= objective["latency_p95_objective_seconds"], f"{name}: {group} p95 {p95}"
        assert not (result.alerts_active & SLO_ALERTS), f"{name}: unexpected alerts {result.alerts_active}"
    assert scenario.results["peak"].external_fetches["success"] > 0, "No successful Cinema City fetch was recorded."


def test_l4_metrics_are_complete_and_low_cardinality(scenario):
    prom = scenario.stack.prometheus
    families = (
        "http_server_request_duration_seconds_bucket", "http_server_request_duration_seconds_count",
        "http_server_request_duration_seconds_sum", "pycinwa_catalog_lookups_total",
        "pycinwa_database_errors_total", "pycinwa_watchlist_exports_total",
        "pycinwa_external_api_fetches_total", "pycinwa_external_api_fetch_duration_seconds_bucket",
        "pycinwa_refresh_jobs_total",
    )
    for family in families:
        assert prom.query(f"count({family})"), f"Metric family {family} is missing."
    assert requests.get(scenario.stack.app + "/no-such-page-9f8e7d6c", timeout=10).status_code == 404
    time.sleep(12)  # one export interval plus one scrape
    zero_errors = prom.query('pycinwa_database_errors_total{source="request"}')
    assert zero_errors and all(float(item["value"][1]) == 0 for item in zero_errors), "A zero error counter must be exported."
    routes = {item["metric"]["http_route"] for item in prom.query("count by (http_route) (http_server_request_duration_seconds_count)")}
    assert {"/watchlist/", "/watchlist/export", "/main/", "/movies/", "unmatched"} <= routes
    assert "/main/api/add-to-watchlist/<int:event_id>" in routes
    assert not [route for route in routes if re.search(r"\d{2,}|load\d|session|token", route)], routes
    series = int(float(prom.value("count({__name__=~'http_server_request_duration_seconds.*',job='pycinwa-web'})")))
    assert series < 600, f"HTTP metric cardinality grew to {series} series."
    all_labels = {name for item in prom.query('{job=~"pycinwa-web|pycinwa-worker"}') for name in item["metric"]}
    assert not all_labels & {"user", "username", "user_id", "request_id", "url", "path", "screening_id"}, all_labels
    health = prom.query('http_server_request_duration_seconds_count{http_route=~"/health.*"}')
    assert not health, "Health checks must not be recorded as business requests."


def test_l5_external_api_outage_does_not_take_saved_watchlists_down(scenario):
    result = scenario.results["fault"]
    assert result.external_fetches["error"] > 0, "The controlled outage produced no failed fetch."
    assert "ExternalApiFailing" in result.alerts_active, f"No external API alert; active: {result.alerts_active}"
    assert_within_objectives(result, "watchlist")
    assert_within_objectives(result, "search")
    assert not (result.alerts_active & (SLO_ALERTS - {"TelemetryMissing"})), result.alerts_active


def test_l6_recovery_restores_fetching_and_clears_every_alert(scenario):
    result = scenario.results["recovery"]
    assert result.external_fetches["success"] > 0, "No fetch succeeded after the substitute API recovered."
    assert_within_objectives(result, "watchlist")
    assert scenario.resolved == [], f"Alerts still firing 90 s after recovery: {scenario.resolved}"


def test_l7_grafana_dashboard_is_provisioned_and_every_panel_query_executes(scenario):
    stack = scenario.stack
    auth = ("admin", stack.grafana_password)
    assert requests.get(stack.grafana + "/api/health", timeout=10).json()["database"] == "ok"
    found = requests.get(stack.grafana + "/api/search", params={"query": "Pycinwa overview"}, auth=auth, timeout=10).json()
    assert [item["uid"] for item in found] == ["pycinwa-overview"], found
    health = requests.get(stack.grafana + "/api/datasources/uid/prometheus/health", auth=auth, timeout=15).json()
    assert health["status"] == "OK", health
    dashboard = json.loads(Path(ROOT / "observability/grafana/dashboards/pycinwa-overview.json").read_text(encoding="utf-8"))
    must_have_data = {
        "Request rate by route", "Responses by status code", "Cinema City fetches by outcome (worker)",
        "Screening lookups by data freshness", "Telemetry pipeline (1 = up)", "Database errors by source",
    }
    seen = set()
    for panel in dashboard["panels"]:
        for query in panel["targets"]:
            response = requests.get(
                stack.grafana + "/api/datasources/proxy/uid/prometheus/api/v1/query",
                params={"query": query["expr"]}, auth=auth, timeout=15)
            body = response.json()
            assert response.status_code == 200 and body["status"] == "success", (panel["title"], body)
            if panel["title"] in must_have_data:
                assert body["data"]["result"], f"Panel {panel['title']!r} has no data after the load test."
                seen.add(panel["title"])
    assert seen == must_have_data


def test_l8_json_logs_carry_the_request_id_and_no_secrets(scenario):
    stack = scenario.stack
    account = scenario.accounts[0]
    request_id = "p9-corr-" + "0123456789abcdef"
    response = requests.get(stack.app + "/watchlist/", cookies=account.cookies,
                            headers={"X-Request-ID": request_id}, timeout=10)
    assert response.status_code == 200 and response.headers["X-Request-ID"] == request_id
    generated = requests.get(stack.app + "/main/", timeout=10).headers["X-Request-ID"]
    assert re.fullmatch(r"[0-9a-f]{32}", generated)
    time.sleep(1)
    lines = [line for line in stack.logs("app").splitlines() if line.startswith("{")]
    entries = [json.loads(line) for line in lines]
    matching = [item for item in entries if item.get("request_id") == request_id and item.get("event") == "http_request_completed"]
    assert len(matching) == 1, matching
    assert matching[0]["route"] == "/watchlist/" and matching[0]["status"] == 200 and "duration_ms" in matching[0]
    text = "\n".join(lines)
    for secret in (account.cookies["session"], stack.env["SECRET_KEY"], stack.env["POSTGRES_PASSWORD"], account.csrf_token):
        assert secret not in text, "A secret value appeared in the application log."
    assert "load0" not in text, "A user name appeared in the application log."
    worker = [json.loads(line) for line in stack.logs("worker").splitlines() if line.startswith("{")]
    assert any("job_id=" in item["message"] for item in worker), "Worker logs lack job identifiers."


def test_l10_database_outage_is_visible_and_saved_watchlists_survive_it(scenario):
    stack, prom = scenario.stack, scenario.stack.prometheus
    account = scenario.accounts[1]
    saved = re.compile(r"/main/api/remove-from-watchlist/\d+")

    def watchlist():
        return requests.get(stack.app + "/watchlist/", cookies=account.cookies, timeout=20)

    before = len(saved.findall(watchlist().text))
    assert before > 0
    stack.compose("stop", "db")
    try:
        assert watchlist().status_code == 503
        assert requests.get(stack.app + "/health/live", timeout=10).status_code == 200
        assert requests.get(stack.app + "/health/ready", timeout=10).status_code == 503
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and "DatabaseErrors" not in prom.firing():
            watchlist()
            time.sleep(1)
        assert "DatabaseErrors" in prom.firing(), "The database outage raised no alert."
    finally:
        stack.compose("start", "db")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and requests.get(stack.app + "/health/ready", timeout=10).status_code != 200:
        time.sleep(2)
    recovered = watchlist()
    assert recovered.status_code == 200 and len(saved.findall(recovered.text)) == before, "Saved items were lost."
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline and prom.firing():
        time.sleep(3)
    assert not prom.firing(), f"Alerts did not clear after the database returned: {prom.firing()}"


def test_l9_silent_telemetry_alerts_and_no_data_is_not_reported_as_healthy(scenario):
    stack, prom = scenario.stack, scenario.stack.prometheus
    stack.compose("stop", "otel-collector")
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and "TelemetryMissing" not in prom.firing():
            time.sleep(3)
        assert "TelemetryMissing" in prom.firing(), "Silent telemetry did not raise TelemetryMissing."
        # With no samples the rate is 0 but the ratio and the quantile must have no value (not 0 errors).
        assert prom.value("pycinwa:watchlist_request_rate") == 0
        assert prom.value("pycinwa:watchlist_error_ratio") is None
        assert prom.value("pycinwa:watchlist_latency_p95_seconds") is None
    finally:
        stack.compose("start", "otel-collector")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and "TelemetryMissing" in prom.firing():
        time.sleep(3)
    assert "TelemetryMissing" not in prom.firing(), "TelemetryMissing did not resolve after the collector returned."
