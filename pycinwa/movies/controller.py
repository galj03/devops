from datetime import datetime

from pycinwa.database.catalog import BUDAPEST, get_screenings


def fetch_distinct_movies(date: datetime | None = None) -> list:
    """
    Fetches distinct movies which are on air in Hungarian Cinema City cinemas

    Parameters
    ----------
    date: the date from which we want to fetch distinct movies

    Returns
    -------
    a list of distinct movies
    """
    day = (date or datetime.now(BUDAPEST)).date()
    movies = {}
    for event in get_screenings(day):
        movies[str(event.movie.id)] = event.movie
    return list(movies.values())
