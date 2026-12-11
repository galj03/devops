import os
import re
import secrets
import socket
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
import requests

ROOT = Path(__file__).resolve().parents[3]


def available_loopback_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def run_command(arguments, *, env=None, data=None, timeout=180):
    result = subprocess.run(
        arguments, cwd=ROOT, env=env, input=data, capture_output=True, timeout=timeout, check=False,
    )
    if result.returncode:
        details = result.stderr.decode(errors="replace")
        for key in ("POSTGRES_PASSWORD", "SECRET_KEY"):
            if env is not None and env.get(key):
                details = details.replace(env[key], "[redacted]")
        pytest.fail(f"Test infrastructure command failed (exit={result.returncode}, executable={arguments[0]}):\n{details}")
    return result.stdout


@pytest.fixture(scope="session")
def images(record_testsuite_property):
    if os.environ.get("P5_RUN_CONTAINERS") != "1":
        pytest.skip("Deferred: P5_RUN_CONTAINERS=1 explicitly permits container/browser execution.")
    tag = "pycinwa-p5-" + uuid4().hex
    versions = {"previous": tag + ":previous", "current": tag + ":current"}
    candidate = os.environ.get("P6_IMAGE")
    if candidate:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", candidate) or not re.fullmatch(
            r"[0-9a-f]{40}", os.environ.get("P6_APP_VERSION", ""),
        ):
            pytest.fail("P6 requires an immutable local image ID and a full commit version.")
        versions["current"] = candidate
        record_testsuite_property("p6_image_id", candidate)
        record_testsuite_property("p6_commit", os.environ["P6_APP_VERSION"])
    built = []
    try:
        for version, image in versions.items():
            if candidate and version == "current":
                continue
            run_command([
                "docker", "build", "--tag", image, "--build-arg", f"APP_VERSION=p5-{version}",
                "--file", "Dockerfile", ".",
            ], timeout=600)
            built.append(image)
        yield versions
    finally:
        for image in built:
            run_command(["docker", "image", "rm", image])


class Stack:
    def __init__(self, images, empty_env):
        self.images = images
        self.project = "pycinwa-p5-" + uuid4().hex
        host_ports = set()
        while len(host_ports) < 2:
            host_ports.add(available_loopback_port())
        app_port, api_port = host_ports
        self.env = {
            **os.environ, "POSTGRES_PASSWORD": secrets.token_hex(24),
            "SECRET_KEY": secrets.token_hex(32),
            "P5_IMAGE": images["current"] if os.environ.get("P6_IMAGE") else images["previous"],
            "P5_APP_PORT": str(app_port), "P5_API_PORT": str(api_port),
            "P5_DB_HOST": "db", "P5_DB_NAME": "pycinwa",
        }
        self.empty_env = empty_env

    def compose(self, *args, data=None):
        assert re.fullmatch(r"pycinwa-p5-[0-9a-f]{32}", self.project)
        return run_command([
            "docker", "compose", "--env-file", str(self.empty_env), "--project-name", self.project,
            "--file", "compose.p5.yaml", *args,
        ], env=self.env, data=data)

    def endpoint(self, service, port):
        address = self.compose("port", service, str(port)).decode().strip()
        assert re.fullmatch(r"127\.0\.0\.1:\d+", address)
        return "http://" + address

    def start_app(self):
        self.compose(
            "up", "--detach", "--wait", "--wait-timeout", "90",
            "--force-recreate", "app", "worker",
        )
        self.url = self.endpoint("app", 8000)
        response = requests.get(self.url + "/health/ready", timeout=5)
        assert response.status_code == 200
        if os.environ.get("P6_IMAGE") and self.env["P5_IMAGE"] == self.images["current"]:
            assert response.headers["X-App-Version"] == os.environ["P6_APP_VERSION"]

    def sql(self, statement):
        return self.compose("exec", "-T", "db", "psql", "-U", "pycinwa", "-d", "pycinwa",
                            "-v", "ON_ERROR_STOP=1", "-Atc", statement).decode().strip()

    def mode(self, mode):
        response = requests.post(self.api + "/control", json={"mode": mode}, timeout=5)
        response.raise_for_status()


@pytest.fixture
def stack(images, tmp_path):
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="ascii")
    stack = Stack(images, empty_env)
    try:
        stack.compose("up", "--detach", "--wait", "--wait-timeout", "90", "db", "api")
        stack.api = stack.endpoint("api", 8080)
        assert requests.get(stack.api + "/health", timeout=5).status_code == 200
        stack.compose("run", "--rm", "--no-deps", "app", "python", "-m", "alembic", "upgrade", "head")
        stack.compose("run", "--rm", "--no-deps", "app", "python", "-m", "alembic", "check")
        stack.start_app()
        yield stack
    finally:
        # Only the randomly generated, dedicated test project's volumes are removed.
        stack.compose("--profile", "restore", "down", "--volumes", "--remove-orphans")


@pytest.fixture
def browser(stack):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(accept_downloads=True)
    # No production CDN, poster or live cinema request is allowed by the browser.
    context.route(re.compile(r"https://.*"), lambda route: route.abort())
    page = context.new_page()
    page.set_default_timeout(10000)
    try:
        yield page
    finally:
        context.close()
