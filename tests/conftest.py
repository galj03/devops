from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from sqlalchemy.sql.dml import Delete, Insert

from app import create_app
from pycinwa.auth import establish_login
from pycinwa.database import Cinema, Movie, Screening, User


class MockDatabase:
    """Interpret only P3 watchlist/auth query parameters, without a DB service."""

    def __init__(self):
        self.users = {
            index: User(id=index, username=f"User{index}", username_normalized=f"user{index}", password_hash="synthetic")
            for index in (1, 2)
        }
        self.screenings = {1: Screening(
            id=1, external_id="0001",
            cinema=Cinema(id="1126", name="Baseline Cinema"),
            movie=Movie(id="0002", name="Baseline Movie", length_minutes=90, attributes=[]),
            starts_at=datetime(2026, 11, 7, 17, tzinfo=timezone.utc),
            booking_link="https://example.invalid/booking", attributes=[], sold_out=False,
            updated_at=datetime(2026, 11, 6, 12, tzinfo=timezone.utc), is_current=True,
        )}
        self.items = set()
        self.auth_attempts = 0
        self.statements = []

    def get(self, model, identity):
        return (self.users if model is User else self.screenings).get(identity)

    def add(self, user):
        user.id = max(self.users) + 1
        self.users[user.id] = user

    def flush(self):
        pass

    def execute(self, statement):
        self.statements.append(statement)
        params = statement.compile().params
        if isinstance(statement, Insert) and statement.table.name == "watchlist_items":
            self.items.add((params["user_id"], params["screening_id"]))
        elif isinstance(statement, Delete) and statement.table.name == "watchlist_items":
            self.items = {item for item in self.items if item[0] != params["user_id_1"]}

    def scalar(self, statement):
        self.statements.append(statement)
        params = statement.compile().params
        if isinstance(statement, Insert):
            assert statement.table.name == "auth_rate_limits"
            self.auth_attempts += 1
            return self.auth_attempts
        if isinstance(statement, Delete):
            item = (params["user_id_1"], params["screening_id_1"])
            if item in self.items:
                self.items.remove(item)
                return item[1]
            return None
        return next((user for user in self.users.values()
                     if user.username_normalized == params["username_normalized_1"]), None)

    def scalars(self, statement):
        self.statements.append(statement)
        user_id = statement.compile().params["user_id_1"]
        return [screening for index, screening in self.screenings.items() if (user_id, index) in self.items]


@pytest.fixture
def web(monkeypatch):
    store = MockDatabase()

    @contextmanager
    def mocked_transaction(engine):
        yield store

    monkeypatch.setattr("app.create_database_engine", lambda url: Mock())
    monkeypatch.setattr("pycinwa.auth.transaction", mocked_transaction)
    monkeypatch.setattr("pycinwa.watchlist.controller.transaction", mocked_transaction)
    app = create_app({
        "TESTING": True, "SECRET_KEY": "synthetic-test-secret-not-a-real-key",
        "DATABASE_URL": "postgresql+psycopg://localhost/unused",
        "SESSION_COOKIE_SECURE": False,
    })
    return app, app.test_client(), store


@pytest.fixture
def sign_in():
    def sign_in_client(client, user_id=1):
        with client.application.test_request_context():
            establish_login(user_id)
            from flask import session
            state = dict(session)
        with client.session_transaction() as session:
            session.clear()
            session.update(state)
    return sign_in_client


@pytest.fixture
def post_form():
    def post(client, path, data=None):
        with client.session_transaction() as state:
            token = state.get("csrf_token")
        return client.post(path, data={"csrf_token": token, **(data or {})})
    return post
