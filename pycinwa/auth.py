import hashlib
import hmac
import re
import secrets
import time
from functools import wraps
from urllib.parse import urlsplit

from flask import (
    Blueprint, abort, current_app, g, redirect, render_template,
    request, session, url_for,
)
from sqlalchemy import case, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from pycinwa.database import User, transaction
from pycinwa.database.models import AuthRateLimit

auth = Blueprint("auth", __name__, url_prefix="/auth", template_folder="templates")
HASH_METHOD = "pbkdf2:sha256:1000000"
DUMMY_HASH = HASH_METHOD + "$pycinwa-dummy-salt$" + "0" * 64
AUTH_WINDOW_SECONDS = 900
AUTH_ATTEMPTS = 10


def database_engine():
    return current_app.extensions["database"]


def safe_next(target: str | None) -> str:
    if not target or not target.startswith("/") or target.startswith("//"):
        return url_for("main.load_main")
    if "\\" in target or any(ord(char) < 32 for char in target):
        return url_for("main.load_main")
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc:
        return url_for("main.load_main")
    return target


def csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def initialize_auth(app) -> None:
    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def authentication_and_csrf():
        g.user = None
        if request.blueprint == "health":
            return None
        user_id = session.get("user_id")
        if user_id is not None:
            issued = session.get("logged_in_at")
            now = time.time()
            if type(user_id) is not int or type(issued) not in (float, int) or not 0 <= now - issued < 8 * 60 * 60:
                session.clear()
            else:
                with transaction(database_engine()) as db:
                    user = db.get(User, user_id)
                    if user is not None:
                        g.user = {"id": user.id, "username": user.username}
                if g.user is None:
                    session.clear()
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            # Anonymous protected requests must reach the 401/redirect guard.
            if request.blueprint != "auth" and g.user is None:
                return None
            expected = session.get("csrf_token")
            supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not isinstance(expected, str) or not supplied or not hmac.compare_digest(expected.encode(), supplied.encode()):
                abort(400, description="Invalid or missing CSRF token. Reload the form and try again.")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if "/api/" in request.path:
                abort(401, description="Sign in before changing your watchlist.")
            return redirect(url_for("auth.login", next=safe_next(request.full_path)))
        return view(*args, **kwargs)
    return wrapped


def validate_registration(username: str, password: str, confirmation: str) -> str | None:
    if re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", username) is None:
        return "Username must contain 3-64 ASCII letters, numbers, dots, hyphens or underscores."
    if not 12 <= len(password) <= 128:
        return "Password must contain 12-128 characters."
    if password != confirmation:
        return "Passwords do not match."
    return None


def register_user(username: str, password: str) -> int:
    message = validate_registration(username, password, password)
    if message:
        raise ValueError(message)
    try:
        with transaction(database_engine()) as db:
            user = User(
                username=username, username_normalized=username.lower(),
                password_hash=generate_password_hash(password, method=HASH_METHOD),
            )
            db.add(user)
            db.flush()
            user_id = user.id
        return user_id
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) != "uq_users_username_normalized":
            raise
        raise ValueError("This username is already taken.") from exc


def check_auth_limit() -> None:
    key = hmac.new(
        current_app.secret_key.encode(), (request.remote_addr or "unknown").encode(),
        hashlib.sha256,
    ).hexdigest()
    expired = AuthRateLimit.window_started_at <= func.now() - text("interval '15 minutes'")
    statement = insert(AuthRateLimit).values(
        key=key, window_started_at=func.now(), attempts=1,
    ).on_conflict_do_update(
        index_elements=[AuthRateLimit.key],
        set_={
            "window_started_at": case((expired, func.now()), else_=AuthRateLimit.window_started_at),
            "attempts": case((expired, 1), else_=func.least(AuthRateLimit.attempts + 1, AUTH_ATTEMPTS + 1)),
        },
    ).returning(AuthRateLimit.attempts)
    with transaction(database_engine()) as db:
        db.execute(delete(AuthRateLimit).where(
            AuthRateLimit.window_started_at < func.now() - text("interval '1 day'"),
        ))
        attempts = db.scalar(statement)
    if attempts > AUTH_ATTEMPTS:
        current_app.logger.warning("Authentication rate limit exceeded.")
        response = current_app.make_response(("Too many attempts. Try again in 15 minutes.", 429))
        response.headers["Retry-After"] = str(AUTH_WINDOW_SECONDS)
        abort(response)


def establish_login(user_id: int) -> None:
    session.clear()
    session.permanent = True
    session["user_id"] = user_id
    session["logged_in_at"] = time.time()
    csrf_token()


@auth.route("/register", methods=["GET", "POST"])
def register():
    message = None
    username = ""
    if request.method == "POST":
        check_auth_limit()
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        message = validate_registration(username, password, request.form.get("confirmation", ""))
        if message is None:
            try:
                user_id = register_user(username, password)
            except ValueError as exc:
                message = str(exc)
            else:
                establish_login(user_id)
                return redirect(url_for("watchlist.load_watchlist"))
        current_app.logger.warning("Registration rejected.")
    return render_template("auth.html", registering=True, message=message, username=username), 400 if message else 200


@auth.route("/login", methods=["GET", "POST"])
def login():
    target = safe_next(request.values.get("next"))
    message = None
    username = ""
    if request.method == "POST":
        check_auth_limit()
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        with transaction(database_engine()) as db:
            user = db.scalar(select(User).where(User.username_normalized == username.lower()))
            password_hash = user.password_hash if user else DUMMY_HASH
            valid = 12 <= len(password) <= 128 and check_password_hash(password_hash, password)
            user_id = user.id if user and valid else None
        if user_id is not None:
            establish_login(user_id)
            return redirect(target)
        message = "Invalid username or password."
        current_app.logger.warning("Login rejected.")
    return render_template(
        "auth.html", registering=False, message=message, username=username, next_url=target,
    ), 401 if message else 200


@auth.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("main.load_main"))
