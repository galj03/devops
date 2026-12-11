from datetime import timedelta, datetime

from flask import Blueprint, g, render_template

from pycinwa.movies.controller import fetch_distinct_movies
from pycinwa.database.catalog import BUDAPEST

movies = Blueprint('movies', __name__, static_folder='static',
                   template_folder='templates',
                   url_prefix='/movies')


@movies.get('/')
def load_movies():
    """
    Load all movies which are on air in Hungarian Cinema City cinemas

    Returns
    -------
    The movies page, with the following content:
    movies: the movies which are on air in Hungarian Cinema City cinemas
    """
    distinct_movies = (
        fetch_distinct_movies(datetime.now(BUDAPEST) + timedelta(days=1)))
    return render_template(
        "movies.html", movies=distinct_movies,
        catalog_refresh=g.get("catalog_refresh", {"entries": []}),
    )
