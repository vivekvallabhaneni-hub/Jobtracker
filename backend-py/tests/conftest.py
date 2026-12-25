"""Test setup: the whole app against a throwaway PostgreSQL database (jobtracker_test in the docker compose Postgres).

The schema is dropped and rebuilt from migrations/ once per test run. Rate limits and the Gmail scheduler are off
(tests/test_rate_limits.py turns the limiter on). Override with TEST_DB_URL.
"""
from __future__ import annotations

import os
import uuid

os.environ["DB_URL"] = os.environ.get("TEST_DB_URL", "postgresql+psycopg://jobtracker:jobtracker@localhost:5432/jobtracker_test")
os.environ["DB_SSLMODE"] = os.environ.get("TEST_DB_SSLMODE", "")  # the .env value is for the real database
os.environ["RATE_LIMITS_ENABLED"] = "false"
os.environ["GMAIL_SCHEDULER_ENABLED"] = "false"
os.environ["APP_PROFILE"] = "test"
os.environ.setdefault("FRONTEND_URL", "http://localhost:5173")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.db import engine, session_scope  # noqa: E402
from app.models import User  # noqa: E402
from app.security import tokens  # noqa: E402

PASSWORD = "correct-horse-1"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    with engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    yield


@pytest.fixture(scope="session")
def app(_schema):
    from app.main import app as fastapi_app
    return fastapi_app


@pytest.fixture()
def client(app):
    with TestClient(app) as c:  # runs startup (migrations) once per test; already-applied ones are skipped
        yield c


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_user(email: str | None = None, name: str = "Test User", verified: bool = True) -> User:
    """A user straight in the database (no signup emails), for tests of everything but sign-up itself."""
    with session_scope() as db:
        u = User(name=name, email=email or f"user-{uuid.uuid4()}@example.com", email_verified=verified, token_version=0)
        db.add(u)
        db.flush()
        return u


def new_user_token(email: str | None = None) -> str:
    return tokens.issue(make_user(email)).value


@pytest.fixture()
def token() -> str:
    """Bearer token of a fresh signed-in user."""
    return new_user_token()
