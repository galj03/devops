from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import current_app
from sqlalchemy.exc import IntegrityError, OperationalError
from werkzeug.security import check_password_hash

from app import create_app
from pycinwa.auth import HASH_METHOD, register_user, safe_next, validate_registration


@pytest.mark.parametrize("username,password,confirmation", [
    ("ab", "long-password", "long-password"),
    ("a" * 65, "long-password", "long-password"),
    ("invalid name", "long-password", "long-password"),
    ("nonascii-\u00e9", "long-password", "long-password"),
    ("valid", "short", "short"),
    ("valid", "a" * 129, "a" * 129),
    ("valid", "long-password", "other-password"),
])
def test_registration_validation(username, password, confirmation):
    assert validate_registration(username, password, confirmation)


@pytest.mark.parametrize("username,password", [("Ab_1", "a" * 12), ("A" * 64, "a" * 128)])
def test_registration_boundaries(username, password):
    assert validate_registration(username, password, password) is None


def test_web_registration_logs_in_with_clean_session_and_hash(web, post_form):
    app, client, store = web
    assert client.get("/auth/register").status_code == 200
    with client.session_transaction() as state:
        old_token = state["csrf_token"]
        state["fetched"] = ["synthetic obsolete state"]
    data = {"username": "NewUser", "password": "synthetic-password", "confirmation": "synthetic-password"}
    assert post_form(client, "/auth/register", {**data, "confirmation": "wrong"}).status_code == 400
    assert len(store.users) == 2
    response = post_form(client, "/auth/register", data)
    assert response.status_code == 302
    assert response.location.endswith("/watchlist/")
    with client.session_transaction() as state:
        assert set(state) == {"user_id", "logged_in_at", "_permanent", "csrf_token"}
        assert state["user_id"] == 3
        assert state["csrf_token"] != old_token
    user = store.users[3]
    assert user.username_normalized == "newuser"
    assert user.password_hash.startswith(HASH_METHOD + "$")
    assert check_password_hash(user.password_hash, data["password"])


def test_login_logout_new_browser_and_case_insensitive_name(web, post_form, monkeypatch):
    app, client, store = web
    monkeypatch.setattr("pycinwa.auth.check_password_hash", lambda stored, supplied: supplied == "synthetic-password")
    client.get("/auth/login")
    wrong = post_form(client, "/auth/login", {"username": "User1", "password": "wrong-password"})
    assert wrong.status_code == 401
    assert b"Invalid username or password" in wrong.data
    assert post_form(client, "/auth/login", {"username": "uSER1", "password": "synthetic-password", "next": "/watchlist/"}).status_code == 302
    post_form(client, "/main/api/add-to-watchlist/1")
    old_state = client.get_cookie("session").value
    assert post_form(client, "/auth/logout").status_code == 302
    assert client.get("/watchlist/").status_code == 302
    fresh = app.test_client()
    fresh.get("/auth/login")
    assert post_form(fresh, "/auth/login", {"username": "USER1", "password": "synthetic-password"}).status_code == 302
    assert b"Baseline Movie" in fresh.get("/watchlist/").data
    assert fresh.get_cookie("session").value != old_state


@pytest.mark.parametrize("path", [
    "/auth/register", "/auth/login", "/auth/logout", "/watchlist/reset",
    "/watchlist/export", "/main/api/add-to-watchlist/1", "/main/api/remove-from-watchlist/1",
])
def test_csrf_protects_every_post(web, sign_in, path):
    app, client, store = web
    sign_in(client)
    assert client.post(path).status_code == 400
    assert client.post(path, data={"csrf_token": "wrong"}).status_code == 400
    assert client.post(path, data={"csrf_token": "\u00e9"}).status_code == 400
    assert store.items == set()


def test_expired_deleted_or_forged_user_cannot_access_list(web, sign_in):
    app, client, store = web
    sign_in(client)
    with client.session_transaction() as state:
        issued = state["logged_in_at"]
    with patch("pycinwa.auth.time.time", return_value=issued + 8 * 3600 - 1):
        assert client.get("/watchlist/").status_code == 200
        with client.session_transaction() as state:
            assert state["logged_in_at"] == issued
    with patch("pycinwa.auth.time.time", return_value=issued + 8 * 3600):
        assert client.get("/watchlist/").status_code == 302
    for user_id in (999, "1"):
        sign_in(client, user_id)
        assert client.get("/watchlist/").status_code == 302
    sign_in(client)
    store.users.pop(1)
    assert client.get("/watchlist/").status_code == 302


@pytest.mark.parametrize("target", [
    "https://example.invalid/", "//example.invalid/", "/\\example.invalid/",
    "relative", "/\nexample.invalid/", "///example.invalid/",
])
def test_return_urls_cannot_leave_application(web, target):
    app, client, store = web
    with app.test_request_context():
        assert safe_next(target) == "/main/"
        assert safe_next("/watchlist/?a=1") == "/watchlist/?a=1"


def test_auth_limit_shared_by_registration_and_login(web, post_form):
    app, client, store = web
    client.get("/auth/login")
    for _ in range(10):
        assert post_form(client, "/auth/login", {"password": "short"}).status_code == 401
    response = post_form(client, "/auth/register", {"username": "valid"})
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "900"
    assert len(store.users) == 2
    statements = [statement for statement in store.statements if getattr(statement, "table", None) is not None]
    statement = next(statement for statement in statements if statement.table.name == "auth_rate_limits" and hasattr(statement, "_post_values_clause"))
    assert "ON CONFLICT" in str(statement)
    assert "127.0.0.1" not in str(statement.compile().params)


def test_unique_username_error_only_and_transaction_failures_propagate(web):
    app, client, store = web
    for constraint in ("uq_users_username_normalized", "other_constraint"):
        error = IntegrityError("synthetic", {}, SimpleNamespace(diag=SimpleNamespace(constraint_name=constraint)))
        with app.app_context(), patch("pycinwa.auth.generate_password_hash", return_value="synthetic"), patch.object(store, "flush", side_effect=error):
            if constraint == "uq_users_username_normalized":
                with pytest.raises(ValueError, match="already taken"):
                    register_user("valid", "long-password")
            else:
                with pytest.raises(IntegrityError):
                    register_user("valid", "long-password")


def test_database_failure_is_explicit_not_empty_success(web, sign_in):
    app, client, store = web
    sign_in(client)
    with patch.object(store, "get", side_effect=OperationalError("synthetic", {}, Exception("synthetic"))):
        assert client.get("/watchlist/").status_code == 503


def test_configuration_cookie_attributes_and_cli(web):
    app, client, store = web
    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(ValueError, match="SECRET_KEY"):
            create_app()
    assert app.config["SESSION_COOKIE_HTTPONLY"]
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    app.config["SESSION_COOKIE_SECURE"] = True
    header = client.get("/auth/login").headers["Set-Cookie"]
    assert "Secure" in header and "HttpOnly" in header and "SameSite=Lax" in header

    def create_in_context(username, password):
        assert current_app == app
        return 3

    with patch("app.register_user", side_effect=create_in_context) as register:
        result = app.test_cli_runner().invoke(args=["create-user", "--username", "CliUser"], input="synthetic-password\nsynthetic-password\n")
        assert result.exit_code == 0
        register.assert_called_once_with("CliUser", "synthetic-password")
        assert "synthetic-password" not in result.output
