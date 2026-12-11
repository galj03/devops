# pycinwa

[![CI - main](https://img.shields.io/github/actions/workflow/status/galj03/devops/ci.yaml?branch=main&label=CI%20-%20main&logo=github)](https://github.com/galj03/devops/actions/workflows/ci.yaml?query=branch%3Amain+event%3Apush)
[![CI - develop](https://img.shields.io/github/actions/workflow/status/galj03/devops/ci.yaml?branch=develop&label=CI%20-%20develop&logo=github)](https://github.com/galj03/devops/actions/workflows/ci.yaml?query=branch%3Adevelop+event%3Apush)

## A web program to comfortably view and export events from the Hungarian Cinema City.

### This project is being made as a mandatory assignment on the Cloud and DevOps course at the University of Szeged. The work is still in progress, and the functionalities may change during development.

## Development plan

The DevOps development plan, database migration, test strategy and acceptance criteria are documented in [the development plan (Hungarian)](docs/fejlesztesi-terv.md).

P1 is complete: [baseline evidence, user decisions and target data model (Hungarian)](docs/p1-kiindulas-es-dontesek.md).

P2 implements the PostgreSQL data model, Alembic migrations, hash-locked dependencies and persistent-volume Compose configuration. Its recorded native verification passed **23 tests**. For P3, successful P2 container execution is **assumed at the user's request**, not newly measured. See [the historical P2 evidence (Hungarian)](docs/p2-adatbazis-es-ellenorzes.md).

P3 implements web registration/login/logout, signed cookie sessions, CSRF, database-backed authentication throttling and per-user PostgreSQL watchlists. Search and movie pages read persisted screenings; export uses in-memory ICS rather than shared files. Its historical verification was **55 offline tests passed; 16 PostgreSQL tests skipped**. See [P3 behavior and user flows (Hungarian)](docs/p3-hitelesites-es-watchlist.md).

P4 implements bounded API requests/retries, complete response validation, visible stale-cache fallback, Budapest/DST time validation and independently buffered private ICS exports. **150 offline tests passed; 22 PostgreSQL tests skipped.** Successful real P2/P3 Docker execution is assumed at the user's request, not newly measured. No Docker command, container, server, image build or environment installation was run for P4. See [P4 behavior, evidence and deferred acceptance (Hungarian)](docs/p4-api-frissites-es-export.md).

P5 adds **9 unit + 8 integration + 7 browser/system acceptance cases**, strict JUnit report gates, GitHub Actions, a non-root Gunicorn runtime image and health/version endpoints. Historical verification: **172 passed, 37 skipped; 96.28% application statement coverage**. P2/P3/P4 real Docker success is assumed at the user's request, not newly measured. No Docker command, container, browser, database server or image build was run for P5. The current workflow runs container-based jobs automatically on pull requests; manual runs still require explicit opt-in. See [P5 acceptance mapping, reproduction and deferred evidence (Hungarian)](docs/p5-tesztek-es-ci.md).

P6 implements **manual, default-branch-only GHCR publication**, pinned Trivy dependency/image/secret gates, CycloneDX SBOM and commit → tested image ID → registry digest evidence. All HIGH/CRITICAL vulnerabilities block, including unfixed findings; there are no exceptions. The system tests consume the exact candidate later published, without rebuilding it. Historical verification: **225 offline tests passed, 37 skipped; 53 P6 tests with 93.96% release-gate statement coverage**. The 2026-12-10 Alpine image refresh passed **298 tests, 9 skipped**; Trivy found 0 HIGH/CRITICAL in app/tooling images and 1 CRITICAL + 25 HIGH in PostgreSQL 19 Alpine (`gosu`). The database image is not currently covered by the P6 image gate. See [P6 policy, scan results and release procedure (Hungarian)](docs/p6-artifact-es-biztonsagi-kapuk.md).

P7 implements **isolated kind/Kubernetes staging and production**, retained PostgreSQL PVCs, scoped Argo CD auto-sync/self-heal, ordered migration/version-check hooks, and offline promotion/compatible rollback of the exact published P6 digest. Publication remains manual; production promotion requires separate confirmation and the exact staging release. Initial overlays intentionally contain no fabricated application release. **42 new offline P7 tests passed; the combined P6/P7 run passed 95 tests with 96.43% P7 release-tool statement coverage**, including actual local Kustomize rendering. No Docker command, container, cluster, server or remote CI was run. Real cluster/GitOps/rollback acceptance remains deferred. See [P7 architecture, secrets, reproduction and rollback runbook (Hungarian)](docs/p7-gitops-es-kornyezetek.md).

## Initialization

The repository can be cloned via the following command:

    git clone https://github.com/galj03/devops.git

For local development, run these commands from the cloned repository in PowerShell (verified with Python 3.12.10):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r .\requirements-dev.txt
# Set DATABASE_URL and a stable, generated SECRET_KEY in the process environment first.
# DATABASE_URL must use postgresql+psycopg and point to your development database.
$env:SESSION_COOKIE_SECURE = "false"  # loopback HTTP only; default is true
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m flask --app app:create_app run
```

PyCharm is not required. This starts the Flask development server, not a production WSGI deployment. PostgreSQL and `SECRET_KEY` are mandatory; the application does not automatically load `.env`, create a database or migrate the schema. Browsing enqueues a Cinema City refresh when the 15-minute database cache expires; the separate worker fetches and stores it. The page shows saved data while refreshing, or a loading/error state when no previous result exists, and updates after the worker finishes. Saved watchlists and export never fetch the API. For runtime-only dependencies, install the hash-locked `requirements.txt` instead.

Optional process environment settings: `CINEMA_API_BASE_URL` (default Cinema City HTTPS endpoint), `CINEMA_API_CONNECT_TIMEOUT=2` and `CINEMA_API_READ_TIMEOUT=5` (positive, finite seconds), and `WORKER_POLL_INTERVAL=1` (seconds). Each cinema/date GET has at most **two attempts**, with one 0.1-second retry delay, only for connection/timeout errors or HTTP 429/500/502/503/504. Redirects, other HTTP errors and invalid payloads are not retried. Worker jobs have at most five attempts with delayed retries and a 60-second lease.

`scripts\Initialize-LocalEnvironment.ps1` creates an ignored `.env` with separate generated database/session secrets and a local HTTP cookie flag, without overwriting an existing file. A P2-era `.env` needs a newly generated stable `SECRET_KEY`. Set these values in the process environment without printing them; use `SESSION_COOKIE_SECURE=true` behind HTTPS.

Register at **http://127.0.0.1:5000/auth/register**; successful registration signs you in automatically. Alternatively, create an account with an interactive, hidden password prompt:

```powershell
.\.venv\Scripts\python.exe -m flask --app app:create_app create-user
```

**Migration notice:** legacy filesystem-session watchlists are not imported. Export them from the old application before switching if needed; ICS re-import is not implemented. No legacy session files are read or deleted.

After starting the application, the website will be available at **http://127.0.0.1:5000**.
When running the app natively instead of Compose, start the background worker in a
second terminal with the same environment:

```powershell
.\.venv\Scripts\python.exe -m pycinwa.worker
```

## Checks without containers

```powershell
$env:TEST_DATABASE_URL = ""
$env:P5_RUN_CONTAINERS = ""
$env:P6_IMAGE = ""
$env:P6_APP_VERSION = ""
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

With these explicit offline settings, **273 pass and 37 skip**: 22 PostgreSQL regression cases (including queue/worker processing), 8 P5 integration cases and 7 P5 system cases are deferred. This is not full database or packaged-system verification. Offline tests mock database I/O and never contact the live cinema API. P7 additionally renders both active Kubernetes overlays using local `kubectl kustomize` when kubectl is available, without contacting a cluster. P1's baseline expectations have been updated where P3/P4 intentionally change session, authentication, timezone and HTTP behavior.

Run the P5 unit acceptance/report gate without services:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\acceptance\test_unit.py -q -p no:cacheprovider --junitxml=reports\unit.xml
.\.venv\Scripts\python.exe -m scripts.check_p5_report unit reports\unit.xml
.\.venv\Scripts\python.exe -m flake8 app.py pycin pycinwa tests scripts setup.py
```

The [CI workflow](.github/workflows/ci.yaml) runs lint, these nine acceptance cases, offline regressions/coverage and native Trivy source dependency/secret gates on push and pull request. Pull requests also run PostgreSQL integration and image/browser system checks automatically; manual **workflow_dispatch** runs still require **run_container_checks=true**. Each acceptance category requires its exact number of unique successful cases; skips, duplicates, missing cases and failures reject the report. CI uploads commit-named JUnit/coverage artifacts.

**publish_release=false** is the default. Publication additionally requires **publish_release=true**, container permission, the repository default branch and all source/image/test/SBOM gates. GHCR receives `ghcr.io/<owner>/<repository>:sha-<full commit>`; deployment must use the immutable `@sha256:...` reference from the validated `release.json`, not the tag. SBOM and hashed release evidence are retained in the system workflow artifact for 90 days; archive them before expiry. Raw secret matches are never uploaded. See [the complete P6 release/secret policy](docs/p6-artifact-es-biztonsagi-kapuk.md). No release workflow has been started during this implementation.

The historical P2 local checker below **starts and restarts its own PostgreSQL server**. Do not run it while service startup is prohibited:

```powershell
.\scripts\Test-P2Local.ps1
# If installed elsewhere:
.\scripts\Test-P2Local.ps1 -PostgresBin "C:\path\to\PostgreSQL\18\bin" -Port 55432
```

The script creates its own temporary, password-protected, loopback-only PostgreSQL cluster. It migrates the current schema, runs the current tests, compares stored data after reconnect and database restart, then stops and removes only its own cluster. It does not use or stop an existing PostgreSQL service. It was not run during P3.

When service-based checking is permitted, set a separate disposable `TEST_DATABASE_URL` and run the 22 P2/P3/P4 acceptance tests against an already available PostgreSQL:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_database.py tests\test_web_database.py -q -p no:cacheprovider
```

The focused command above now includes all 22 P2/P3/P4 PostgreSQL tests, including six deferred P4 cases for actual data preservation/recovery, successful empty refresh and parallel private export.

For an existing disposable development database, set `DATABASE_URL` to a `postgresql+psycopg` URL and run:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
```

Never put a real password in committed files or paste a connection URL into a public log. Database tests use a separate `TEST_DATABASE_URL` and create/drop randomly named test databases; the supplied account must have `CREATEDB`. Do not use production credentials.

## Compose environment (P5 runtime verification deferred)

Only run this when container execution is permitted:

```powershell
.\scripts\Initialize-LocalEnvironment.ps1
docker compose up -d --wait db
docker compose run --rm --build migrate
docker compose up -d --build --wait app worker
```

The application is available at **http://127.0.0.1:5000**. The app and separate worker share the runtime image; the worker has database and outbound API access but no published port. Migration is an explicit step before starting either service, not a worker startup side effect. The runtime [Dockerfile](Dockerfile) uses a digest-pinned Python 3.12.13 Alpine base, applies current Alpine package updates at build time, installs hash-locked runtime dependencies, runs Gunicorn as UID/GID 10001, and uses a read-only root filesystem and bounded temporary storage. The stable session secret comes from the ignored `.env`; its generated `SESSION_COOKIE_SECURE=false` setting is for loopback HTTP only. Use HTTPS and secure cookies for deployment.

PostgreSQL 19 Alpine has no published host port, uses an internal network and stores data in the project-scoped `postgres_data` volume mounted at `/var/lib/postgresql`. A separate outbound application network permits Cinema City API requests. The [tooling image](Dockerfile.p2) remains for migrations/tests, **not the production web application**.

`GET /health/live` does not use authentication, the database or the external API. `GET /health/ready` returns 200 only when the database is reachable with schema revision `0003`; otherwise it logs the failure class and returns a detail-free 503. Compose uses readiness. `X-App-Version` identifies the build (`APP_VERSION` build argument, default `development`); health checks do not expose credentials or trigger API refresh.

The `.\scripts\Test-P2Compose.ps1` verification passed on 2026-12-10 in a dedicated project using PostgreSQL 19 Alpine: **298 passed, 9 skipped**, with migration drift, reconnection, restart and container-replacement persistence checks passing. The Alpine runtime also became healthy against that database and returned HTTP 200 from `/health/ready`. The checker itself finishes with `down` **without deleting the volume**; the disposable test volume was removed after verification. Changing the Compose project name selects a different volume; deleting the development volume loses the data.

The separate [P5 test stack](compose.p5.yaml) uses generated test secrets, randomly named projects/volumes, ephemeral loopback ports and an internal-only controlled API substitute. Its teardown deletes **only its own test volumes**, never the development volume. See [P5 instructions](docs/p5-tesztek-es-ci.md) before enabling it.

## Available web pages and features

### Main page

On the main page, movie events are listed.
These events can be filtered using the **filtered search** provided on top of the page, right under the navbar.

Some filters can be left out, only the given filters are applied.

After signing in, events can be added to your private ***watchlist*** using the star button next to them. Duplicate additions do not create duplicate entries.

### Watchlist page

Lists only the signed-in user's database-backed watchlist. Signing in from another browser restores access to the same saved list; session expiry does not delete it.

Rows show the last update time and mark old programme data, screenings no longer in the current programme, and already-started screenings. These entries are preserved and can still be removed or exported.

The watchlist can be reset by clicking on the *Reset* button.

The events from the watchlist can be exported and downloaded in an .ics file.
These files can be imported by *Google Calendar*, for example.

Downloads use UTC timestamps with the real elapsed movie duration, stable screening UIDs and `Cache-Control: private, no-store`. Each request has its own memory buffer; no shared export file is created.

### Movies page

Lists all the different movies which are on air in the Hungarian Cinema City cinemas.

The trailers on the movies can be viewed by clicking on the play button by the movie posters.
