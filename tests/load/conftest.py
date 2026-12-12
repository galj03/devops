"""P9 load-test infrastructure: a disposable Compose project with the application, the
controlled Cinema City substitute and the OpenTelemetry Collector/Prometheus/Grafana stack.

Everything is opt-in (``P9_RUN_LOAD=1``) and uses a random project name, random loopback
ports, generated secrets and its own volumes; teardown removes only that project.
"""

import json
import os
import re
import secrets
import socket
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

import pytest
import requests

from tests.load import loadgen
from tests.load.prom import Prometheus, parse_bound, quantile

ROOT = Path(__file__).resolve().parents[2]
POLICY = json.loads((ROOT / "policy" / "slo.json").read_text(encoding="utf-8"))
REPORT_DIR = ROOT / "reports" / "load"
FLUSH_SECONDS = 12  # one OTLP export interval + one scrape + margin
RULES = (
    "pycinwa:watchlist_request_rate", "pycinwa:watchlist_error_ratio", "pycinwa:watchlist_latency_p95_seconds",
    "pycinwa:search_request_rate", "pycinwa:search_error_ratio", "pycinwa:search_latency_p95_seconds",
    "pycinwa:external_api_fetch_rate", "pycinwa:external_api_error_ratio", "pycinwa:external_api_fetch_p95_seconds",
)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def run(arguments, *, env=None, timeout=600, check=True):
    result = subprocess.run(arguments, cwd=ROOT, env=env, capture_output=True, timeout=timeout, check=False)
    if check and result.returncode:
        details = result.stderr.decode(errors="replace")[-3000:]
        pytest.fail(f"Command failed (exit={result.returncode}, executable={arguments[0]}):\n{details}")
    return result.stdout


class Stack:
    def __init__(self, image: str, empty_env: Path):
        self.project = "pycinwa-p9-" + uuid4().hex
        self.empty_env = empty_env
        ports = set()
        while len(ports) < 4:
            ports.add(free_port())
        app_port, api_port, prometheus_port, grafana_port = sorted(ports)
        self.grafana_password = secrets.token_hex(16)
        self.env = {
            **os.environ,
            "POSTGRES_PASSWORD": secrets.token_hex(24), "SECRET_KEY": secrets.token_hex(32),
            "GRAFANA_ADMIN_PASSWORD": self.grafana_password,
            "P5_IMAGE": image, "P5_APP_PORT": str(app_port), "P5_API_PORT": str(api_port),
            "PROMETHEUS_PORT": str(prometheus_port), "GRAFANA_PORT": str(grafana_port),
            "DEPLOYMENT_ENVIRONMENT": "load-test",
        }
        self.app = f"http://127.0.0.1:{app_port}"
        self.api = f"http://127.0.0.1:{api_port}"
        self.prometheus = Prometheus(f"http://127.0.0.1:{prometheus_port}")
        self.grafana = f"http://127.0.0.1:{grafana_port}"

    def compose(self, *args, check=True, timeout=600):
        assert re.fullmatch(r"pycinwa-p9-[0-9a-f]{32}", self.project)
        return run([
            "docker", "compose", "--env-file", str(self.empty_env), "--project-name", self.project,
            "--file", "compose.p5.yaml", "--file", "compose.observability.yaml", *args,
        ], env=self.env, check=check, timeout=timeout)

    def start(self):
        wait = str(POLICY["load"]["ready_timeout_seconds"])
        self.compose("up", "--detach", "--wait", "--wait-timeout", wait,
                     "db", "api", "otel-collector", "prometheus", "grafana")
        self.compose("run", "--rm", "--no-deps", "app", "python", "-m", "alembic", "upgrade", "head")
        self.compose("up", "--detach", "--wait", "--wait-timeout", wait, "app", "worker")

    def logs(self, service: str) -> str:
        return self.compose("logs", "--no-color", "--no-log-prefix", service).decode(errors="replace")

    def stub_mode(self, mode: str):
        requests.post(self.api + "/control", json={"mode": mode}, timeout=5).raise_for_status()


@pytest.fixture(scope="module")
def stack(tmp_path_factory, record_testsuite_property):
    if os.environ.get("P9_RUN_LOAD") != "1":
        pytest.skip("Deferred: P9_RUN_LOAD=1 explicitly permits the container load test.")
    image = os.environ.get("P6_IMAGE")
    built = None
    if image:
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", image), "P6_IMAGE must be an immutable local image ID."
        record_testsuite_property("p6_image_id", image)
        record_testsuite_property("p6_commit", os.environ.get("P6_APP_VERSION", ""))
    else:
        built = image = "pycinwa-p9-" + uuid4().hex + ":load"
        run(["docker", "build", "--tag", built, "--build-arg", "APP_VERSION=p9-load", "--file", "Dockerfile", "."])
    empty_env = tmp_path_factory.mktemp("p9") / "empty.env"
    empty_env.write_text("", encoding="ascii")
    instance = Stack(image, empty_env)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        instance.start()
        yield instance
    finally:
        for service in ("app", "worker", "otel-collector", "prometheus", "grafana"):
            (REPORT_DIR / f"{service}.log").write_text(instance.logs(service), encoding="utf-8")
        # Only this random project's containers, networks and volumes are removed.
        instance.compose("down", "--volumes", "--remove-orphans", check=False)
        if built:
            run(["docker", "image", "rm", built], check=False)


def snapshot(prom: Prometheus) -> dict:
    """Raw counters/buckets summed over all processes; exact, so phase deltas need no extrapolation."""
    job = POLICY["measurement"]["job"]
    taken = {}
    for group in ("watchlist", "search"):
        routes = "|".join(POLICY["slis"][group]["routes"])
        selector = f'job="{job}",http_route=~"{routes}"'
        counts = prom.query(f"sum by (http_response_status_code) (http_server_request_duration_seconds_count{{{selector}}})")
        buckets = prom.query(
            f'sum by (le) (http_server_request_duration_seconds_bucket{{{selector},http_response_status_code=~"2.."}})')
        taken[group] = {
            "counts": {item["metric"]["http_response_status_code"]: float(item["value"][1]) for item in counts},
            "buckets": {parse_bound(item["metric"]["le"]): float(item["value"][1]) for item in buckets},
        }
    fetches = prom.query('sum by (outcome) (pycinwa_external_api_fetches_total{job="pycinwa-worker"})')
    taken["external"] = {item["metric"]["outcome"]: float(item["value"][1]) for item in fetches}
    return taken


def server_sli(before: dict, after: dict, group: str) -> dict:
    counts = {
        status: after[group]["counts"].get(status, 0.0) - before[group]["counts"].get(status, 0.0)
        for status in after[group]["counts"]
    }
    good = sum(value for status, value in counts.items() if status.startswith("2"))
    bad = sum(value for status, value in counts.items() if status.startswith("5"))
    buckets = {
        bound: value - before[group]["buckets"].get(bound, 0.0) for bound, value in after[group]["buckets"].items()
    }
    return {
        "requests": sum(counts.values()),
        "eligible": good + bad,
        "availability": good / (good + bad) if good + bad else None,
        "p95_seconds": quantile(0.95, buckets),
    }


@dataclass
class PhaseResult:
    name: str
    virtual_users: int
    seconds: int
    samples: list
    client: dict = field(default_factory=dict)
    server: dict = field(default_factory=dict)
    external_fetches: dict = field(default_factory=dict)
    rules: dict = field(default_factory=dict)
    alerts_active: set = field(default_factory=set)


class Scenario:
    def __init__(self, stack: Stack):
        self.stack = stack
        self.results: dict[str, PhaseResult] = {}
        self.accounts = []
        self.primed_days = loadgen.future_days(1, 3)
        self.cold_days = loadgen.future_days(4, 5)
        self.fault_days = loadgen.future_days(9, 10)
        self.recovery_days = loadgen.future_days(19, 5)
        self.resolved = None

    def prepare(self):
        base = self.stack.app
        for index in range(POLICY["load"]["accounts"]):
            self.accounts.append(loadgen.register_account(base, f"load{index}", secrets.token_urlsafe(18)))
        loadgen.prime_catalog(base, self.accounts[0], self.primed_days)
        loadgen.assign_screenings(base, self.accounts, self.primed_days[0])
        # Startup alerts (for example TelemetryMissing before the first export) are not part of any phase.
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and self.stack.prometheus.firing():
            time.sleep(3)
        assert not self.stack.prometheus.firing(), "Alerts still firing before the baseline."

    def phase(self, name: str, days: list) -> PhaseResult:
        spec = POLICY["load"][name]
        prom = self.stack.prometheus
        began = time.monotonic()
        time.sleep(FLUSH_SECONDS)
        before = snapshot(prom)
        phase = loadgen.Phase(self.stack.app, self.accounts, days, POLICY["load"]["mix"],
                              POLICY["load"]["think_time_seconds"], seed=len(self.results) + 1)
        samples = phase.run(spec["virtual_users"], spec["seconds"])
        time.sleep(FLUSH_SECONDS)
        after = snapshot(prom)
        result = PhaseResult(name, spec["virtual_users"], spec["seconds"], samples)
        for group, kinds in (("watchlist", loadgen.WATCHLIST_KINDS), ("search", loadgen.SEARCH_KINDS)):
            result.client[group] = loadgen.summarize(samples, kinds)
            result.server[group] = server_sli(before, after, group)
        result.external_fetches = {
            outcome: after["external"].get(outcome, 0.0) - before["external"].get(outcome, 0.0)
            for outcome in ("success", "error")
        }
        result.rules = {name_: prom.value(name_) for name_ in RULES}
        result.alerts_active = prom.ever_active(int(time.monotonic() - began) + 2)
        self.results[name] = result
        return result

    def execute(self):
        self.prepare()
        self.phase("baseline", self.primed_days)
        self.phase("peak", self.primed_days + self.cold_days)
        self.stack.stub_mode("error")
        try:
            self.phase("fault", self.fault_days)
        finally:
            self.stack.stub_mode("success")
        # Failed jobs keep a 5-minute re-enqueue cooldown, so recovery is shown on days not requested yet.
        self.phase("recovery", self.primed_days + self.recovery_days)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and self.stack.prometheus.firing():
            time.sleep(3)
        self.resolved = sorted(self.stack.prometheus.firing())

    def write_report(self):
        document = {
            "policy": POLICY,
            "phases": {
                name_: {
                    "virtual_users": item.virtual_users, "seconds": item.seconds,
                    "client": item.client, "server": item.server, "external_fetches": item.external_fetches,
                    "rules": item.rules, "alerts_active": sorted(item.alerts_active),
                }
                for name_, item in self.results.items()
            },
            "firing_after_recovery": self.resolved,
        }
        (REPORT_DIR / "summary.json").write_text(json.dumps(document, indent=2, default=str) + "\n", encoding="utf-8")


@pytest.fixture(scope="module")
def scenario(stack):
    instance = Scenario(stack)
    try:
        instance.execute()
    finally:
        instance.write_report()
    return instance
