from flask import Blueprint, current_app, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

health = Blueprint("health", __name__, url_prefix="/health")


def version_header(response):
    response.headers["X-App-Version"] = current_app.config["APP_VERSION"]
    return response


@health.get("/live")
def live():
    return jsonify(status="ok")


@health.get("/ready")
def ready():
    try:
        with current_app.extensions["database"].connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
            if revision != "0002":
                current_app.logger.error("Readiness failed: schema revision mismatch.")
                return jsonify(status="unavailable"), 503
    except SQLAlchemyError as exc:
        current_app.logger.error("Readiness failed (%s).", type(exc).__name__)
        return jsonify(status="unavailable"), 503
    return jsonify(status="ok")
