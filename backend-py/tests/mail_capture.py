"""Stand-in for SMTP: keeps every email so tests can "open" the verification / reset links.

Use the `mailer` fixture (or install() / uninstall()) to swap it in for app.mail.mailer's configured mailer.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass

import pytest

from app.mail import mailer as mail_module

_TOKEN = re.compile(r"token=([A-Za-z0-9_-]+)")


@dataclass(frozen=True)
class Sent:
    to: str
    subject: str
    body: str


class CapturingMailer:
    def __init__(self) -> None:
        self._sent: list[Sent] = []
        self._lock = threading.Lock()

    def send(self, to: str, subject: str, body: str) -> None:
        with self._lock:
            self._sent.append(Sent(to.lower(), subject, body))

    def to(self, email: str) -> list[Sent]:
        with self._lock:
            return [s for s in self._sent if s.to == email.lower()]

    def last(self, email: str, subject_contains: str) -> Sent:
        matches = [s for s in self.to(email) if subject_contains in s.subject]
        if not matches:
            raise AssertionError(f'No "{subject_contains}" email was sent to {email}; got {self.to(email)}')
        return matches[-1]

    def sent_to(self, email: str, subject_contains: str) -> bool:
        return any(subject_contains in s.subject for s in self.to(email))

    def token_in(self, email: str, subject_contains: str) -> str:
        """The one-time token inside the link of the most recent matching email."""
        m = _TOKEN.search(self.last(email, subject_contains).body)
        if not m:
            raise AssertionError("No token link in the email")
        return m.group(1)


# One shared instance (like the Java test's static list); addresses are unique per test, so tests don't interfere.
CAPTURED = CapturingMailer()


def install() -> CapturingMailer:
    mail_module.set_mailer(CAPTURED)
    return CAPTURED


def uninstall() -> None:
    mail_module.set_mailer(None)


@pytest.fixture()
def mailer():
    m = install()
    yield m
    uninstall()


# ---------------------------------------------------------------- journeys through the real endpoints (ApiTestSupport)

def signup_only(client, name: str, email: str, password: str) -> None:
    """Signs up only (the account stays unverified)."""
    r = client.post("/api/v1/auth/signup", json={"name": name, "email": email, "password": password})
    assert r.status_code == 202, r.text


def verify_email(client, email: str) -> None:
    """Opens the link from the most recent verification email."""
    token = CAPTURED.token_in(email, "Confirm your email")
    r = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert r.status_code == 204, r.text


def login(client, email: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def signup(client, name: str, email: str, password: str) -> str:
    """Full journey: sign up, confirm the email, sign in. Returns the access token."""
    signup_only(client, name, email, password)
    verify_email(client, email)
    return login(client, email, password)
