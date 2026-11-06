# pycinwa

## A web program to comfortably view and export events from the Hungarian Cinema City.

### This project was made as a mandatory assignment on the Advanced Python course at the University of Szeged.

## Development plan

The DevOps development plan, database migration, test strategy and acceptance criteria are documented in [the development plan (Hungarian)](docs/fejlesztesi-terv.md).

P1 is complete: [baseline evidence, user decisions and target data model (Hungarian)](docs/p1-kiindulas-es-dontesek.md). PostgreSQL, web registration and the deployment pipeline remain planned work.

## Initialization

The repository can be cloned via the following command:

    git clone https://github.com/galj03/devops.git

For the inherited application, run these commands from the cloned repository in PowerShell (Python 3.12.10 was checked in P1; this is not the final runtime selection):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
.\.venv\Scripts\python.exe .\app.py
```

PyCharm is not required. This starts the development server, not the planned containerized deployment. Normal browsing still depends on the live Cinema City API.

After starting the application, the website will be available at **http://127.0.0.1:5000**.

## Baseline checks

```powershell
.\.venv\Scripts\python.exe -m pip install pytest==8.3.5 tox==4.24.1
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m tox run -e py312 -- -q -p no:cacheprovider
```

P1 result: **13 passed** (5 inherited tests and 8 offline characterization tests). Some tests deliberately capture existing errors; they must change with the corresponding fixes. The default TOX run also requires Python 3.10, which was not available in P1. See [the baseline report](docs/p1-kiindulas-es-dontesek.md) for results, warnings and remaining work.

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