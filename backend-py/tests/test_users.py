"""/api/v1/me: profile, password, sessions, security activity, export and account deletion (UserController.java)."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.db import session_scope
from app.models import AuditEvent, User
from app.security import tokens
from tests.conftest import bearer, make_user
from tests.mail_capture import CAPTURED, login, mailer, signup  # noqa: F401

pytestmark = pytest.mark.usefixtures("mailer")


def email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4()}@example.com"


def test_get_me_returns_the_profile(client):
    u = make_user(email("me"), name="Mee Self")
    r = client.get("/api/v1/me", headers=bearer(tokens.issue(u).value))
    assert r.status_code == 200
    body = r.json()
    assert body == {"id": str(u.id), "name": "Mee Self", "email": u.email, "profileImage": None, "hasPassword": False,
                    "googleLinked": False, "emailVerified": True, "createdAt": body["createdAt"]}
    assert body["createdAt"].endswith("Z")


def test_me_needs_a_token(client):
    r = client.get("/api/v1/me")
    assert r.status_code == 401 and r.json()["code"] == "UNAUTHORIZED"


def test_patch_updates_name_and_picture(client, token):
    r = client.patch("/api/v1/me", headers=bearer(token), json={"name": "  New Name  ", "profileImage": " https://img.example/a.png "})
    assert r.status_code == 200
    assert r.json()["name"] == "New Name"
    assert r.json()["profileImage"] == "https://img.example/a.png"

    # blank name is ignored; blank picture clears it
    r = client.patch("/api/v1/me", headers=bearer(token), json={"name": "  ", "profileImage": ""})
    assert r.json()["name"] == "New Name" and r.json()["profileImage"] is None
    assert client.get("/api/v1/me", headers=bearer(token)).json()["name"] == "New Name"


def test_patch_refuses_non_https_pictures_and_long_names(client, token):
    for bad in ["javascript:alert(1)", "data:image/png;base64,AAAA", "http://img.example/a.png"]:
        r = client.patch("/api/v1/me", headers=bearer(token), json={"profileImage": bad})
        assert r.status_code == 400 and r.json()["code"] == "INVALID_URL"
    r = client.patch("/api/v1/me", headers=bearer(token), json={"name": "x" * 256})
    assert r.status_code == 400 and r.json()["code"] == "VALIDATION_FAILED"
    assert r.json()["errors"] == {"name": "size must be between 0 and 255"}


def test_google_only_accounts_set_a_first_password_without_a_current_one(client):
    u = make_user(email("first"), name="Gina Rao")
    r = client.post("/api/v1/me/password", headers=bearer(tokens.issue(u).value), json={"newPassword": "a-brand-new-passphrase"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["hasPassword"] is True
    assert CAPTURED.sent_to(u.email, "password was changed")
    login(client, u.email, "a-brand-new-passphrase")


def test_change_password_requires_a_new_password(client, token):
    r = client.post("/api/v1/me/password", headers=bearer(token), json={})
    assert r.status_code == 400 and r.json()["errors"] == {"newPassword": "must not be blank"}
    r = client.post("/api/v1/me/password", headers=bearer(token), json={"newPassword": "   "})
    assert r.status_code == 400 and r.json()["errors"] == {"newPassword": "must not be blank"}


def test_wrong_current_passwords_are_rate_limited(client):
    from app.security.rate_limiter import limiter
    e = email("guess")
    token = signup(client, "Gue Ss", e, "first-long-passphrase")
    limiter.set_enabled(True)
    try:
        for _ in range(5):
            r = client.post("/api/v1/me/password", headers=bearer(token),
                            json={"currentPassword": "wrong-one-here", "newPassword": "second-long-passphrase"})
            assert r.json()["code"] == "WRONG_PASSWORD"
        r = client.post("/api/v1/me/password", headers=bearer(token),
                        json={"currentPassword": "first-long-passphrase", "newPassword": "second-long-passphrase"})
        assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED"
    finally:
        limiter.set_enabled(None)
        limiter.reset()


def test_revoke_sessions_signs_out_everywhere(client):
    u = make_user(email("revoke"))
    token = tokens.issue(u).value
    assert client.post("/api/v1/me/sessions/revoke", headers=bearer(token)).status_code == 204
    assert client.get("/api/v1/me", headers=bearer(token)).status_code == 401
    with session_scope() as db:
        assert db.get(User, u.id).token_version == 1
        types = db.scalars(select(AuditEvent.event_type).where(AuditEvent.user_id == u.id)).all()
    assert types == ["SESSIONS_REVOKED"]


def test_security_events_shape(client):
    u = make_user(email("events"))
    token = tokens.issue(u).value
    client.post("/api/v1/me/sessions/revoke", headers={**bearer(token), "User-Agent": "Test Browser/1.0"})
    token = tokens.issue(u.__class__(id=u.id, email=u.email, token_version=1)).value
    events = client.get("/api/v1/me/security-events", headers=bearer(token)).json()
    assert len(events) == 1
    ev = events[0]
    assert set(ev) == {"id", "type", "ip", "device", "at"}
    assert ev["type"] == "SESSIONS_REVOKED" and ev["device"] == "Test Browser/1.0" and ev["ip"] == "testclient"
    assert ev["at"].endswith("Z")


def test_export_downloads_profile_and_applications(client):
    u = make_user(email("export"), name="Ex Port")
    token = tokens.issue(u).value
    r = client.get("/api/v1/me/export", headers=bearer(token))
    assert r.status_code == 200, r.text
    assert r.headers["Content-Disposition"] == 'attachment; filename="job-tracker-export.json"'
    body = r.json()
    assert set(body) == {"exportedAt", "user", "applications"}
    assert body["user"]["email"] == u.email
    assert body["applications"] == []
    events = client.get("/api/v1/me/security-events", headers=bearer(token)).json()
    assert [e["type"] for e in events] == ["DATA_EXPORTED"]


def test_delete_removes_the_account_and_everything_with_it(client):
    e = email("delete")
    token = signup(client, "De Lete", e, "long-secure-passphrase")
    r = client.delete("/api/v1/me", headers=bearer(token))
    assert r.status_code == 200 and r.json() == {"status": "deleted"}
    with session_scope() as db:
        assert db.scalars(select(User).where(User.email == e)).first() is None
    assert client.get("/api/v1/me", headers=bearer(token)).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": e, "password": "long-secure-passphrase"})
    assert r.status_code == 401
