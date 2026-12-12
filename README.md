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

P8 adds **OpenTofu 1.12.6 for the local kind cluster only** (see [OpenTofu: local kind cluster](#opentofu-local-kind-cluster-p8)). It runs in a pinned toolbox container, keeps its state locally and refuses every plan that is not a plain create or no-op. Namespaces, Argo CD, secrets and releases stay in the P7 flow. **31 offline tests pass.** A disposable cluster was really created, planned again without changes, and destroyed with Docker Desktop; the P7 bootstrap/Argo CD on an OpenTofu-created cluster was **not** run.

P9 (observability half) adds OpenTelemetry metrics, a Collector → Prometheus → Grafana stack, JSON logs with request IDs, SLI/SLO rules and a **10-case load test** (see [Observability and load tests](#observability-and-load-tests-p9)). In the recorded 2026-12-12 run all ten cases passed: both SLIs held at 24 virtual users (about 190 SLI requests/s) and during a controlled Cinema City outage, and a database outage raised an alert without losing saved watchlists. The CI jobs `observability-check` and `load-test` are wired in (the load summary is part of the release evidence manifest and gates publication) but have not run remotely; backup/RTO/RPO work remains open. See [the P9 document (Hungarian)](docs/p9-megfigyelhetoseg-es-terheles.md).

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

## OpenTofu: local kind cluster (P8)

[infra/opentofu](infra/opentofu) declares the single local kind cluster that P7 needs (`pycinwa`, one control-plane node, the digest-pinned `kindest/node:v1.35.8`). It replaces `kind create cluster` in [scripts/Initialize-P7Cluster.ps1](scripts/Initialize-P7Cluster.ps1) only when `-UseOpenTofu` is given; the script-based path and [deploy/kind.yaml](deploy/kind.yaml) remain the fallback. OpenTofu does **not** manage the P7 bootstrap manifests, Argo CD, secrets or applications.

**Prerequisites:** Docker Desktop/Engine with Linux containers, Python 3.12 (the wrapper uses only the standard library, so `.venv` is enough), internet for the first run, and about 2 GB of free disk for the node image. No `tofu` or `kind` installation is needed on the host. Verified on Windows with Docker Desktop; Linux/macOS is expected to work but was not run.

All commands run from the repository root through the wrapper, which executes the checksum-verified OpenTofu 1.12.6 inside the locally built `pycinwa-opentofu:1.12.6` image (base image pinned by digest):

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m scripts.p8_opentofu build      # (re)build the toolbox image; also built on first use
& $py -m scripts.p8_opentofu check      # fmt -check, locked init, validate; no cluster, no Docker socket
& $py -m scripts.p8_opentofu plan       # saved plan + policy check; read-only
Get-Content .\.local\opentofu\plan.txt  # review: addresses, actions, image, name
& $py -m scripts.p8_opentofu apply --allow-cluster-operations
```

Use the cluster from the host without touching your own kubeconfig:

```powershell
$env:KUBECONFIG = (Resolve-Path .\.local\opentofu\kubeconfig)   # this PowerShell session only
kubectl --context kind-pycinwa get nodes
.\scripts\Initialize-P7Cluster.ps1 -AllowClusterOperations -UseOpenTofu   # continue with the P7 bootstrap
```

Keep `KUBECONFIG` set for the later P7 `kubectl` steps (`Set-P7Secrets.ps1`, `Test-P7Deployment.ps1`, the runbook); they all use the `kind-pycinwa` context. For a throwaway rehearsal use another name, which never collides with `pycinwa`; its context is `kind-<name>`:

```powershell
& $py -m scripts.p8_opentofu plan --cluster-name pycinwa-iac-test
& $py -m scripts.p8_opentofu apply --allow-cluster-operations
& $py -m scripts.p8_opentofu destroy --cluster-name pycinwa-iac-test --allow-cluster-operations --confirm-destroy pycinwa-iac-test
```

**What the wrapper enforces** ([scripts/p8_opentofu.py](scripts/p8_opentofu.py), policy in [infra/opentofu/policy.json](infra/opentofu/policy.json)):

- `plan` saves a binary plan and accepts it only if the sole address is `kind_cluster.pycinwa`, its action is `create` or `no-op`, and the name, pinned node image, `wait_for_ready` and the single control-plane node match the policy. Replacement (`delete`+`create`), update, extra resources and real drift are rejected and leave no applicable plan.
- `apply` requires `--allow-cluster-operations`, the unchanged sources and the unchanged saved plan; it re-reads the binary plan instead of trusting editable JSON, and consumes the plan afterwards. After a change, run `plan` again.
- `destroy` requires `--allow-cluster-operations` and `--confirm-destroy <name>`. **It deletes the node container and with it every PostgreSQL PVC; this is not a backup-protected operation.** Take a database backup first.
- Only `plan`, `apply` and `destroy` receive the Docker socket (equivalent to root on the Docker host); `check`, `build` and `lock` do not. The same `check` runs in CI as the `opentofu-check` job (not yet run remotely).
- The provider's refresh turns `null` into empty values in `kind_config`; this is not treated as drift. A real change such as a missing cluster is.

**Limits you must know:**

- Every `kind_cluster` argument forces replacement, so changing the node image or name later means destroying and recreating the cluster and its data. The provider has **no import**: a cluster created by `Initialize-P7Cluster.ps1` without `-UseOpenTofu` cannot be adopted. Delete it (after a backup) and recreate it through OpenTofu, or keep using the script path.
- The state is local and single-user. There is no remote backend or state locking, so do not run two commands at once.
- **Secrets:** `.local/opentofu/` (state, backup, `cluster.tfplan`, `kubeconfig`) contains the cluster's client key and is git-ignored. Never commit, upload or paste it. The wrapper stores only `plan.txt` and a secret-free `plan-summary.json`; the raw plan JSON is not written because it embeds the key.
- OpenTofu skipped signature validation for `tehcyx/kind` 0.13.0 (the registry holds no GPG key for it). Integrity relies on the committed [lock file](infra/opentofu/.terraform.lock.hcl) (`linux_amd64`, `linux_arm64`; the toolbox always runs Linux). The provider embeds kind v0.33.0, the same version P7 requires.
- To change a version, edit `versions.tf`, `variables.tf` and `policy.json` together, run `python -m scripts.p8_opentofu lock`, review the lock diff and commit it separately. A test fails if these pins disagree with each other or with `deploy/kind.yaml`.
- If `apply` is interrupted, run `plan` again, or remove the half-created `<name>-control-plane` container with `destroy` or `docker rm -f` and retry. Never delete `.local/opentofu` while a cluster it manages exists; you would lose the ability to destroy it through OpenTofu.

**Verification status (2026-12-12):** the pure logic is covered by 31 offline tests (`pytest tests/test_p8_opentofu.py`). With Docker Desktop, the toolbox build (checksum verified), `lock`, `check`, `plan`, `apply` of a disposable `pycinwa-iac-test` cluster (1 node, v1.35.8, amd64, image digest as pinned, ready after about 1.5 minutes), a second plan with **No changes**, a rejected replacement plan, the destroy confirmation guards and the confirmed `destroy` were run for real. The user's own kubeconfig was not touched. **Not verified:** the P7 bootstrap, Argo CD and the application on an OpenTofu-created cluster, the `pycinwa`-named cluster itself, and POSIX hosts.

## Observability and load tests (P9)

The web and worker processes push OpenTelemetry metrics (OTLP/HTTP) to an OpenTelemetry Collector; Prometheus scrapes the collector, evaluates the SLI recording rules and alerts, and Grafana shows a provisioned dashboard. The layout follows the c6 lab: [observability/](observability) (collector, Prometheus, rules, promtool tests, Grafana provisioning), [policy/slo.json](policy/slo.json) (the single source of SLI/SLO and load-profile values), [compose.observability.yaml](compose.observability.yaml) (overlay for `compose.yaml` and `compose.p5.yaml`) and [scripts/p9_observability.py](scripts/p9_observability.py). Applications publish no metrics port; the collector's OTLP receiver stays on an internal network, and only Prometheus and Grafana are published on `127.0.0.1`.

```powershell
# Needs GRAFANA_ADMIN_PASSWORD in .env (new .env files get it from scripts\Initialize-LocalEnvironment.ps1; add a generated value to an older one).
docker compose -f compose.yaml -f compose.observability.yaml up -d --build --wait
# Prometheus http://127.0.0.1:9090, Grafana http://127.0.0.1:3000 (user admin) -> dashboard "Pycinwa overview"
```

Static checks (no service is started; promtool and the collector run in the pinned images without network): `python -m scripts.p9_observability check`. Load/SLO test (disposable random-named Compose project with the controlled Cinema City substitute, about 6-7 minutes, needs Docker and internet for the first image pull): `$env:P9_RUN_LOAD = "1"; python -m pytest tests/load -q` (or `tox -e load`); evidence goes to `reports/load/`. Without `P9_RUN_LOAD=1` the ten load cases are skipped. See [P9 plan mapping, SLI definitions, results and CI proposal (Hungarian)](docs/p9-megfigyelhetoseg-es-terheles.md).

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
