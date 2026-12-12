"""P9: static checks and reporting for the observability configuration.

Usage: python -m scripts.p9_observability {check,report [summary.json]}

``check`` validates the OpenTelemetry Collector, Prometheus and rule configuration and
runs the promtool rule unit tests in the same digest-pinned images the stack uses. The
containers get no network and read-only mounts; nothing is started. ``report`` turns the
load-test summary (reports/load/summary.json) into a Markdown table.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "compose.observability.yaml"
OBSERVABILITY = ROOT / "observability"
SUMMARY = ROOT / "reports" / "load" / "summary.json"
DUMMY_ENV = {
    "POSTGRES_PASSWORD": "static-check-only", "SECRET_KEY": "static-check-only-" + "x" * 32,
    "GRAFANA_ADMIN_PASSWORD": "static-check-only", "P5_IMAGE": "pycinwa:static-check",
    "P5_APP_PORT": "5000", "P5_API_PORT": "5001",
}


class CheckError(Exception):
    pass


def service_image(service: str) -> str:
    return yaml.safe_load(OVERLAY.read_text(encoding="utf-8"))["services"][service]["image"]


def run(arguments: list[str], env: dict | None = None) -> str:
    result = subprocess.run(
        arguments, cwd=ROOT, env=env, capture_output=True, text=True, check=False, timeout=300,
    )
    output = (result.stdout + result.stderr).strip()
    if result.returncode:
        raise CheckError(f"{' '.join(arguments[:6])} ...\n{output}")
    return output


def in_container(image: str, entrypoint: str, *arguments: str) -> str:
    return run([
        "docker", "run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp:size=64m,mode=1777",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "--entrypoint", entrypoint,
        "--mount", f"type=bind,source={OBSERVABILITY},target=/etc/prometheus,readonly",
        image, *arguments,
    ])


def check() -> None:
    prometheus = service_image("prometheus")
    steps = [
        ("promtool check config (scrape config and rule files)", lambda: in_container(
            prometheus, "/bin/promtool", "check", "config", "/etc/prometheus/prometheus.yml")),
        ("promtool test rules (numeric SLI contract)", lambda: in_container(
            prometheus, "/bin/promtool", "test", "rules", "/etc/prometheus/tests/rules.test.yml")),
        ("otelcol-contrib validate", lambda: run([
            "docker", "run", "--rm", "--network", "none", "--read-only", "--entrypoint", "/otelcol-contrib",
            "--mount", f"type=bind,source={OBSERVABILITY / 'otel-collector.yaml'},target=/etc/otelcol/config.yaml,readonly",
            service_image("otel-collector"), "validate", "--config=/etc/otelcol/config.yaml"])),
    ]
    environment = {**os.environ, **DUMMY_ENV}
    for base in ("compose.yaml", "compose.p5.yaml"):
        steps.append((f"docker compose config {base} + overlay", lambda base=base: run([
            "docker", "compose", "--file", base,
            "--file", "compose.observability.yaml", "config", "--quiet"], env=environment)))
    for label, step in steps:
        step()
        print(f"OK   {label}")


def percent(value) -> str:
    return "no data" if value is None else f"{value * 100:.2f}%"


def millis(value) -> str:
    return "no data" if value is None else f"{value * 1000:.0f} ms"


def report(path: Path) -> str:
    document = json.loads(path.read_text(encoding="utf-8"))
    lines = [
        "### P9 load test: SLIs per phase",
        "",
        "| Phase | VUs | Group | Requests (client/server) | Availability (client/server) | p95 (client/server) |",
        "|---|---:|---|---:|---|---|",
    ]
    for name, phase in document["phases"].items():
        for group in ("watchlist", "search"):
            client, server = phase["client"][group], phase["server"][group]
            lines.append(
                f"| {name} | {phase['virtual_users']} | {group} | {client['requests']}/{int(server['requests'])} "
                f"| {percent(client['availability'])}/{percent(server['availability'])} "
                f"| {millis(client['p95_seconds'])}/{millis(server['p95_seconds'])} |"
            )
    lines += ["", "| Phase | Cinema City fetches ok/error | Alerts active in the phase |", "|---|---|---|"]
    for name, phase in document["phases"].items():
        fetches = phase["external_fetches"]
        lines.append(f"| {name} | {int(fetches['success'])}/{int(fetches['error'])} | {', '.join(phase['alerts_active']) or 'none'} |")
    firing = document["firing_after_recovery"]
    lines += ["", f"Alerts still firing after recovery: {', '.join(firing) if firing else 'none'}."]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    summary = commands.add_parser("report")
    summary.add_argument("summary", nargs="?", type=Path, default=SUMMARY)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            check()
        else:
            print(report(args.summary))
    except (CheckError, OSError, KeyError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
