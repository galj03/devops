import os
from datetime import timedelta

import click
from flask import Flask, current_app, redirect, render_template, url_for
from flask.cli import with_appcontext
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

from pycin.api import DEFAULT_BASE_URL, UpstreamError, validate_settings
from pycinwa.auth import auth, initialize_auth, register_user, validate_registration
from pycinwa.database import create_database_engine
from pycinwa.error.route import error
from pycinwa.main.route import main
from pycinwa.movies.route import movies
from pycinwa import telemetry
from pycinwa.health import health, version_header
from pycinwa.logs import configure_logging, register_request_hooks
from pycinwa.watchlist.route import watchlist


@click.command("create-user")
@click.option("--username", prompt=True)
@click.password_option(confirmation_prompt=True)
@with_appcontext
def create_user(username: str, password: str) -> None:
    message = validate_registration(username, password, password)
    if message:
        raise click.ClickException(message)
    try:
        register_user(username, password)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    except SQLAlchemyError as exc:
        current_app.logger.error("Account creation failed (%s).", type(exc).__name__)
        raise click.ClickException("Database operation failed.") from exc
    click.echo("Account created.")


def instrument(app: Flask) -> None:
    """JSON logs (outside tests), OpenTelemetry metrics and the request-ID/metric hooks."""
    if not app.testing:
        configure_logging("pycinwa-web")
    telemetry.configure_from_env("pycinwa-web")
    register_request_hooks(app, telemetry.get)


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_REFRESH_EACH_REQUEST=False,
        MAX_CONTENT_LENGTH=16 * 1024,
        APP_VERSION=os.environ.get("APP_VERSION", "development"),
        CINEMA_API_BASE_URL=os.environ.get("CINEMA_API_BASE_URL", DEFAULT_BASE_URL),
        CINEMA_API_CONNECT_TIMEOUT=float(os.environ.get("CINEMA_API_CONNECT_TIMEOUT", "2")),
        CINEMA_API_READ_TIMEOUT=float(os.environ.get("CINEMA_API_READ_TIMEOUT", "5")),
    )
    if config is not None:
        app.config.update(config)
    validate_settings(
        app.config["CINEMA_API_BASE_URL"],
        app.config["CINEMA_API_CONNECT_TIMEOUT"], app.config["CINEMA_API_READ_TIMEOUT"],
    )
    key = app.config["SECRET_KEY"]
    if not isinstance(key, str) or len(key) < 32:
        raise ValueError("SECRET_KEY must be a stable environment secret of at least 32 characters.")
    app.extensions["database"] = create_database_engine(app.config["DATABASE_URL"])
    instrument(app)
    for blueprint in (health, auth, main, error, watchlist, movies):
        app.register_blueprint(blueprint)
    initialize_auth(app)
    app.cli.add_command(create_user)

    app.after_request(version_header)

    @app.get("/")
    def index():
        return redirect(url_for("main.load_main"))

    @app.get("/event-planner")
    def event_planner():
        return redirect(url_for("watchlist.load_watchlist"))

    @app.get("/show-movies")
    def show_movies():
        return redirect(url_for("movies.load_movies"))

    @app.errorhandler(HTTPException)
    def http_error(exc):
        response = exc.get_response()
        response.data = render_template(
            "error.html", error_name=f"HTTP {exc.code} - {exc.name}",
            error_description=exc.description,
        )
        response.content_type = "text/html; charset=utf-8"
        return response

    @app.errorhandler(SQLAlchemyError)
    def database_error(exc):
        app.logger.error("Database request failed (%s).", type(exc).__name__)
        telemetry.get().record_database_error("request")
        return render_template(
            "error.html", error_name="Database unavailable",
            error_description="The database operation failed. Your saved list has not been replaced.",
        ), 503

    @app.errorhandler(UpstreamError)
    def upstream_error(exc):
        app.logger.warning("Cinema API unavailable without a usable cached result.")
        return render_template(
            "error.html", error_name="Cinema City unavailable",
            error_description="Screenings could not be refreshed. Try again later. "
                              "Your saved watchlist and export remain available.",
        ), 503

    return app


if __name__ == "__main__":
    create_app().run()
