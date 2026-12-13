# pycinwa

[![CI - main](https://img.shields.io/github/actions/workflow/status/galj03/devops/ci.yaml?branch=main&label=CI%20-%20main&logo=github)](https://github.com/galj03/devops/actions/workflows/ci.yaml?query=branch%3Amain+event%3Apush)
[![CI - develop](https://img.shields.io/github/actions/workflow/status/galj03/devops/ci.yaml?branch=develop&label=CI%20-%20develop&logo=github)](https://github.com/galj03/devops/actions/workflows/ci.yaml?query=branch%3Adevelop+event%3Apush)

A web application to search and export events of the Hungarian Cinema City. Built as the individual project of the Cloud and DevOps course at the University of Szeged.

## Overview

- **Application:** Flask web app with registration/login, per-user watchlists stored in PostgreSQL, and private ICS calendar export. A separate worker fetches and caches the Cinema City programme through a database job queue, so browsing and export keep working during an API outage.
- **Delivery:** hash-locked dependencies, tox, GitHub Actions (lint, unit, offline regression, PostgreSQL integration, browser system tests, load/SLO test, Trivy source/image/secret scans, CycloneDX SBOM), manual publication of the tested image to GHCR by digest.
- **Deployment:** Docker Compose for local use; Kustomize base + staging/production overlays on kind, synced by Argo CD; OpenTofu for the local kind cluster; promotion and rollback of the exact published digest (`scripts/p7_release.py`).
- **Observability:** OpenTelemetry → Collector → Prometheus → Grafana, JSON logs with request IDs, SLI/SLO rules checked by `promtool`.

## Documentation

| Topic | Document (Hungarian) |
|---|---|
| **User flows, including error and recovery paths** | [docs/felhasznaloi-folyamatok.md](docs/felhasznaloi-folyamatok.md) |
| Development plan and architecture decisions | [docs/fejlesztesi-terv.md](docs/fejlesztesi-terv.md), [P1](docs/p1-kiindulas-es-dontesek.md) |
| Database and migrations | [P2](docs/p2-adatbazis-es-ellenorzes.md) |
| Authentication and watchlist | [P3](docs/p3-hitelesites-es-watchlist.md) |
| Cinema City API, refresh, export | [P4](docs/p4-api-frissites-es-export.md), [worker](docs/hatterworker-terv.md) |
| Tests and CI | [P5](docs/p5-tesztek-es-ci.md) |
| Artifacts, security gates, SBOM, secrets | [P6](docs/p6-artifact-es-biztonsagi-kapuk.md) |
| GitOps, environments, release, rollback | [P7](docs/p7-gitops-es-kornyezetek.md) |
| Observability, SLI/SLO, load test | [P9](docs/p9-megfigyelhetoseg-es-terheles.md) |
| AI-assisted workflow (prompts) | [prompts/](prompts) |

## Reproduction from a clean environment

Prerequisites: Git, Python 3.12, Docker (Desktop or Engine, Linux containers) with Compose v2, PowerShell. Verified on Windows with Docker Desktop. All secrets are generated locally and git-ignored; no real secret is committed.

```powershell
git clone https://github.com/galj03/devops.git
cd devops
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r .\requirements-dev.txt
```

**1. Static and offline checks (no containers, no database):**

```powershell
$env:TEST_DATABASE_URL = ""; $env:P5_RUN_CONTAINERS = ""; $env:P6_IMAGE = ""; $env:P6_APP_VERSION = ""
.\.venv\Scripts\python.exe -m flake8 app.py pycin pycinwa tests scripts setup.py
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Database, integration, system and load cases are skipped in this mode.

**2. Run the application (Compose):**

```powershell
.\scripts\Initialize-LocalEnvironment.ps1        # creates the ignored .env with generated secrets
docker compose up -d --wait db
docker compose run --rm --build migrate
docker compose up -d --build --wait app worker
```

Open **http://127.0.0.1:5000** and register at `/auth/register`. Health: `/health/live`, `/health/ready` (the `X-App-Version` header shows the build). Stop with `docker compose down`; the `postgres_data` volume keeps the data (`down -v` deletes it).

**3. PostgreSQL integration tests** (uses a disposable database; the account needs `CREATEDB`):

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://<user>:<password>@127.0.0.1:<port>/postgres"
.\.venv\Scripts\python.exe -m pytest tests\acceptance\test_integration.py tests\test_database.py tests\test_web_database.py tests\test_worker_database.py -q -p no:cacheprovider
```

**4. Browser system tests of the packaged image** (the user flows in [docs/felhasznaloi-folyamatok.md](docs/felhasznaloi-folyamatok.md)):

```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r .\requirements-browser.txt
.\.venv\Scripts\python.exe -m playwright install chromium
$env:P5_RUN_CONTAINERS = "1"
.\.venv\Scripts\python.exe -m pytest tests\acceptance\system -q -p no:cacheprovider
```

The test stack ([compose.p5.yaml](compose.p5.yaml)) uses generated secrets, random project names and its own volumes, which it deletes afterwards.

**5. Observability and load test:**

```powershell
.\.venv\Scripts\python.exe -m scripts.p9_observability check      # rules, collector, dashboard (pinned images, no network)
$env:P9_RUN_LOAD = "1"; .\.venv\Scripts\python.exe -m pytest tests\load -q   # ~6-7 minutes, evidence in reports\load
# Interactive stack: Prometheus http://127.0.0.1:9090, Grafana http://127.0.0.1:3000 (admin, GRAFANA_ADMIN_PASSWORD from .env)
docker compose -f compose.yaml -f compose.observability.yaml up -d --build --wait
```

**6. Kubernetes (kind), GitOps and rollback:** follow the numbered runbook in [docs/p7-gitops-es-kornyezetek.md](docs/p7-gitops-es-kornyezetek.md). Optionally create the cluster with OpenTofu (below).

**CI:** the [workflow](.github/workflows/ci.yaml) runs on push and pull request; its results are shown by the badges above. Pull requests (and manual runs with `run_container_checks=true`) also run integration, system, load and image-security jobs. Publication to GHCR is manual (`publish_release=true`) and only from the default branch after every gate passes; deployments use the immutable `@sha256:` digest from the validated `release.json`.

## Local development without containers

```powershell
# Set DATABASE_URL (postgresql+psycopg) and a stable, generated SECRET_KEY in the process environment first.
$env:SESSION_COOKIE_SECURE = "false"   # loopback HTTP only; default is true
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m flask --app app:create_app run
.\.venv\Scripts\python.exe -m pycinwa.worker      # second terminal, same environment
```

The app never loads `.env`, creates a database or migrates the schema on its own. A user can also be created with `flask --app app:create_app create-user`. Optional settings: `CINEMA_API_BASE_URL`, `CINEMA_API_CONNECT_TIMEOUT` (2 s), `CINEMA_API_READ_TIMEOUT` (5 s), `WORKER_POLL_INTERVAL` (1 s). Each cinema/date request has at most two attempts; worker jobs have at most five attempts with delayed retries and a 60-second lease. Never put real passwords in committed files.

## Runtime image and Compose

The [Dockerfile](Dockerfile) builds a digest-pinned Python 3.12 Alpine image with hash-locked runtime dependencies, running Gunicorn as UID/GID 10001 with a read-only root filesystem. The app and worker share the image; migration is an explicit step. PostgreSQL has no published host port and stores data in the project-scoped `postgres_data` volume. [Dockerfile.p2](Dockerfile.p2) is the tooling image for migrations and tests, not the production application. The PostgreSQL image is not covered by the image-scan gate (see [P6](docs/p6-artifact-es-biztonsagi-kapuk.md)).

## OpenTofu: local kind cluster

[infra/opentofu](infra/opentofu) declares the single local kind cluster used by the Kubernetes flow (`pycinwa`, one control-plane node, pinned `kindest/node`). OpenTofu runs in a checksum-verified, pinned toolbox container through [scripts/p8_opentofu.py](scripts/p8_opentofu.py); no host `tofu` or `kind` is needed. Namespaces, Argo CD, secrets and releases stay in the P7 flow.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m scripts.p8_opentofu check      # fmt, locked init, validate
& $py -m scripts.p8_opentofu plan       # saved plan + policy check (only create/no-op accepted)
& $py -m scripts.p8_opentofu apply --allow-cluster-operations
$env:KUBECONFIG = (Resolve-Path .\.local\opentofu\kubeconfig)
.\scripts\Initialize-P7Cluster.ps1 -AllowClusterOperations -UseOpenTofu
```

`destroy` additionally needs `--confirm-destroy <name>` and deletes the node and all PostgreSQL volumes, so take a database backup first. State is local and single-user, and `.local/opentofu/` contains the cluster key and is git-ignored. A cluster created without OpenTofu cannot be imported. To change versions, edit `versions.tf`, `variables.tf` and `policy.json` together and run `p8_opentofu lock`.

## Observability

Web and worker push OpenTelemetry metrics to a Collector; Prometheus evaluates the SLI recording rules and alerts, and Grafana shows the provisioned "Pycinwa overview" dashboard. [policy/slo.json](policy/slo.json) is the single source of SLI/SLO values and is checked against the rules, dashboard and load tests. Load/SLO evidence is written to `reports/load/`. See the [P9 document](docs/p9-megfigyelhetoseg-es-terheles.md).

## Application pages

- **Main page:** lists screenings and filters them (title, date, length, cinemas); unused filters are ignored. Signed-in users add screenings to their private watchlist with the star button; duplicates are not created.
- **Watchlist page:** shows the signed-in user's database-backed list, with the last update time and marks for old data, screenings no longer in the programme and already-started screenings. Entries can be removed, reset, or exported to `.ics` (UTC timestamps, real duration, stable UIDs, `Cache-Control: private, no-store`).
- **Movies page:** lists the movies on air, with trailers behind the play button.

Legacy filesystem-session watchlists are not imported.
