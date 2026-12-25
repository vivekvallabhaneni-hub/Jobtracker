"""Port of ProductionSecurityGuardTest.java."""
from __future__ import annotations

import pytest

from app.config import Settings
from app.security import production_guard


def settings(secret: str, frontend: str, origins: str, mail: bool, **kw) -> Settings:
    return Settings(jwt_secret=secret, frontend_url=frontend, cors_allowed_origins=origins, mail_enabled=mail,
                    google_client_id="", gmail_client_id=kw.get("gmail_client_id", ""), gmail_encryption_key="",
                    gmail_redirect_uri="", profile=kw.get("profile", ""))


def test_development_defaults_are_refused():
    problems = production_guard.problems(
        settings("dev-only-secret-change-me-0123456789abcdefghijklmnop", "http://localhost:5173",
                 "http://localhost:5173,chrome-extension://*", False), "jobtracker")
    assert len(problems) == 5


def test_a_proper_configuration_passes():
    problems = production_guard.problems(
        settings("kz8Vq2mT9xWc4RbN7yLd0HsAe5UfJp3GtXo1CiMa6Zr", "https://app.example.com",
                 "https://app.example.com,chrome-extension://abcdefghijklmnopabcdefghijklmnop", True), "S0me-Long-Random-Db-Password")
    assert problems == []


def test_short_secrets_are_refused_even_if_not_the_default():
    problems = production_guard.problems(
        settings("too-short", "https://app.example.com", "https://app.example.com", True), "S0me-Long-Random-Db-Password")
    assert len(problems) == 1
    assert "JWT_SECRET" in problems[0]


# ---------------------------------------------------------------- additions for the Python port

def test_gmail_needs_its_own_key_and_an_https_redirect():
    problems = production_guard.problems(
        settings("kz8Vq2mT9xWc4RbN7yLd0HsAe5UfJp3GtXo1CiMa6Zr", "https://app.example.com", "https://app.example.com", True,
                 gmail_client_id="abc.apps.googleusercontent.com"), "S0me-Long-Random-Db-Password")
    assert len(problems) == 2
    assert "GMAIL_ENCRYPTION_KEY" in problems[0] and "GMAIL_REDIRECT_URI" in problems[1]


def test_check_only_runs_in_the_prod_profile():
    bad = dict(secret="dev-only-x", frontend="http://localhost:5173", origins="*", mail=False)
    production_guard.check(settings(**bad))  # not prod: nothing happens
    s = settings(**bad, profile="prod")
    s.db_url = "postgresql+psycopg://jobtracker:jobtracker@localhost:5432/jobtracker"
    with pytest.raises(RuntimeError, match="Refusing to start in production"):
        production_guard.check(s)
