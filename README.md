# pycinwa

## A web program to comfortably view and export events from the Hungarian Cinema City.

### This project was made as a mandatory assignment on the Advanced Python course at the University of Szeged.

## Development plan

The DevOps development plan, database migration, test strategy and acceptance criteria are documented in [the development plan (Hungarian)](docs/fejlesztesi-terv.md).

P1 is complete: [baseline evidence, user decisions and target data model (Hungarian)](docs/p1-kiindulas-es-dontesek.md).

P2 implements the PostgreSQL data model, Alembic migrations, hash-locked dependencies and persistent-volume Compose configuration. Native PostgreSQL verification passed **23 tests**, including all 13 inherited/baseline tests. **No containers were run**; container image, volume and replacement verification remain pending. See [P2 commands, evidence and limitations (Hungarian)](docs/p2-adatbazis-es-ellenorzes.md).

Web registration, database-backed web routes and session migration remain P3 work; API hardening and ICS changes remain P4 work. The existing web application still uses its inherited filesystem sessions.

## Initialization

The repository can be cloned via the following command:

    git clone https://github.com/galj03/devops.git

For local development, run these commands from the cloned repository in PowerShell (verified with Python 3.12.10):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r .\requirements-dev.txt
.\.venv\Scripts\python.exe .\app.py
```

PyCharm is not required. This starts the inherited development server, not a production WSGI deployment, and does not automatically migrate or use PostgreSQL. Normal browsing still depends on the live Cinema City API. For runtime-only dependencies, install the hash-locked `requirements.txt` instead.

After starting the application, the website will be available at **http://127.0.0.1:5000**.

## Checks without containers

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m tox run -e py312 -- -q -p no:cacheprovider
```

Without `TEST_DATABASE_URL`, the eight real PostgreSQL tests are explicitly skipped: **15 passed, 8 skipped** is not full database verification. P1's 13 tests deliberately capture some existing errors; they must change with the corresponding P3/P4 fixes.

With local PostgreSQL 18.2 binaries installed, run the complete P2 check:

```powershell
.\scripts\Test-P2Local.ps1
# If installed elsewhere:
.\scripts\Test-P2Local.ps1 -PostgresBin "C:\path\to\PostgreSQL\18\bin" -Port 55432
```

The script creates its own temporary, password-protected, loopback-only PostgreSQL cluster. It migrates the schema, runs **23 tests**, compares stored data after reconnect and database restart, then stops and removes only its own cluster. It does not use or stop an existing PostgreSQL service.

For an existing disposable development database, set `DATABASE_URL` to a `postgresql+psycopg` URL and run:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
```

Never put a real password in committed files or paste a connection URL into a public log. Database tests use a separate `TEST_DATABASE_URL` and create/drop randomly named test databases; the supplied account must have `CREATEDB`. Do not use production credentials.

## Optional Compose environment (not executed in P2)

Only run this when container execution is permitted:

```powershell
.\scripts\Initialize-LocalEnvironment.ps1
docker compose up -d --wait db
docker compose run --rm --build migrate
```

PostgreSQL 18.2 has no published host port, uses an internal network and stores data in the project-scoped `postgres_data` volume mounted at `/var/lib/postgresql`. The tooling image is for P2 migrations/tests, **not the production web application**.

The prepared `.\scripts\Test-P2Compose.ps1` verifies migrations, tests, reconnect, database restart and container replacement in a dedicated test project. It finishes with `down` **without deleting the volume**. Changing the Compose project name selects a different volume; deleting the volume loses the data. These container checks have not been run.

## Available web pages and features

### Main page

On the main page, movie events are listed.
These events can be filtered using the **filtered search** provided on top of the page, right under the navbar.

Some filters can be left out, only the given filters are applied.

The events can also be added to a ***watchlist***, by clicking on the star icon next to them.

### Watchlist page

Lists the events which were added to the watchlist.

The watchlist can be reset by clicking on the *Reset* button.

The events from the watchlist can be exported and downloaded in an .ics file.
These files can be imported by *Google Calendar*, for example.

### Movies page

Lists all the different movies which are on air in the Hungarian Cinema City cinemas.

The trailers on the movies can be viewed by clicking on the play button by the movie posters.