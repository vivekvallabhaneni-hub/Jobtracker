"""Port of RateLimitApiTest.java: the rate limits are switched back ON here (they are off in the other tests)."""
from __future__ import annotations

import uuid

import pytest

from app.security.rate_limiter import limiter
from tests.mail_capture import mailer, signup  # noqa: F401

pytestmark = pytest.mark.usefixtures("mailer")


@pytest.fixture(autouse=True)
def _limits_on():
    limiter.reset()
    limiter.set_enabled(True)
    yield
    limiter.set_enabled(None)
    limiter.reset()


def attempt(client, email: str, password: str, expected: int):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == expected, r.text
    return r


def test_repeated_wrong_passwords_lock_the_email_even_for_the_right_password(client):
    email = f"lock-{uuid.uuid4()}@example.com"
    signup(client, "Lock Me", email, "long-secure-passphrase")

    for i in range(5):
        attempt(client, email, f"wrong-guess-{i}", 401)

    # locked: the correct password is refused too, with a wait time
    r = attempt(client, email, "long-secure-passphrase", 429)
    assert r.json()["code"] == "RATE_LIMITED"
    assert "Retry-After" in r.headers


def test_unknown_emails_are_limited_the_same_way(client):
    ghost = f"ghost-{uuid.uuid4()}@example.com"
    for i in range(5):
        attempt(client, ghost, f"wrong-guess-{i}", 401)
    attempt(client, ghost, "wrong-guess-again", 429)  # no difference between "no such account" and "real account"


def test_email_sending_endpoints_are_throttled_per_address(client):
    for i in range(10):
        r = client.post("/api/v1/auth/forgot-password", json={"email": f"flood-{i}@example.com"})
        assert r.status_code == 202
    r = client.post("/api/v1/auth/forgot-password", json={"email": "flood-11@example.com"})
    assert r.status_code == 429
