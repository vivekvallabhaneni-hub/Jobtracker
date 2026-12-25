"""Port of AuthApiTest.java: sign-up with email verification, passwords, sessions and activity, Google sign-in."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.auth import google
from app.auth.google import GoogleUser
from app.db import session_scope
from app.errors import ApiError
from app.models import EmailVerificationToken, PasswordResetToken, User
from tests.conftest import PASSWORD, bearer
from tests.mail_capture import CAPTURED, login, mailer, signup, signup_only, verify_email  # noqa: F401

pytestmark = pytest.mark.usefixtures("mailer")


def email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4()}@example.com"


def new_user_token(client) -> str:
    return signup(client, "Test User", email("user"), PASSWORD)


def post_json(client, path: str, body: dict, expected: int):
    r = client.post(path, json=body)
    assert r.status_code == expected, r.text
    return r


def _verify_token_stored(raw: str) -> bool:
    with session_scope() as db:
        return db.scalars(select(EmailVerificationToken).where(EmailVerificationToken.token_hash == raw)).first() is not None


def _reset_token_stored(raw: str) -> bool:
    with session_scope() as db:
        return db.scalars(select(PasswordResetToken).where(PasswordResetToken.token_hash == raw)).first() is not None


# ---------------------------------------------------------------- email verification

def test_cannot_sign_in_until_the_email_is_confirmed(client):
    e = email("verify")
    signup_only(client, "Asha Rao", e, "s3cret-passphrase")

    # the signup itself gives no token and no session
    assert CAPTURED.sent_to(e, "Confirm your email")

    # right password but unconfirmed -> blocked with a specific code; wrong password -> generic
    r = client.post("/api/v1/auth/login", json={"email": e, "password": "s3cret-passphrase"})
    assert r.status_code == 403
    assert r.json()["code"] == "EMAIL_NOT_VERIFIED"
    r = client.post("/api/v1/auth/login", json={"email": e, "password": "wrong-passphrase"})
    assert r.status_code == 401
    assert r.json()["code"] == "INVALID_CREDENTIALS"

    verify_email(client, e)
    token = login(client, e.upper(), "s3cret-passphrase")  # email is case-insensitive
    r = client.get("/api/v1/me", headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["email"] == e
    assert r.json()["emailVerified"] is True


def test_verification_link_is_single_use_and_stored_hashed(client):
    e = email("once")
    signup_only(client, "Once Only", e, "another-long-pass")
    token = CAPTURED.token_in(e, "Confirm your email")
    assert not _verify_token_stored(token), "raw token is never stored"

    post_json(client, "/api/v1/auth/verify-email", {"token": token}, 204)
    r = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert r.status_code == 400
    assert r.json()["code"] == "INVALID_VERIFICATION_TOKEN"
    post_json(client, "/api/v1/auth/verify-email", {"token": "made-up-token"}, 400)


def test_resend_issues_a_new_link_and_cancels_the_old_one(client):
    e = email("resend")
    signup_only(client, "Re Send", e, "another-long-pass")
    first = CAPTURED.token_in(e, "Confirm your email")

    post_json(client, "/api/v1/auth/resend-verification", {"email": e}, 202)
    second = CAPTURED.token_in(e, "Confirm your email")
    assert second != first

    post_json(client, "/api/v1/auth/verify-email", {"token": first}, 400)
    post_json(client, "/api/v1/auth/verify-email", {"token": second}, 204)

    # an unknown address gets the same answer and no email
    ghost = email("ghost")
    post_json(client, "/api/v1/auth/resend-verification", {"email": ghost}, 202)
    assert CAPTURED.to(ghost) == []


def test_signup_does_not_reveal_whether_an_email_is_registered(client):
    e = email("exists")
    signup(client, "Existing User", e, "s3cret-passphrase")

    r = client.post("/api/v1/auth/signup", json={"name": "Someone Else", "email": e, "password": "different-long-pass"})
    assert r.status_code == 202
    assert r.json()["status"] == "VERIFICATION_SENT"  # identical to a brand-new signup

    # the real owner is told by email, and their password is untouched
    assert CAPTURED.sent_to(e, "already have a Job Tracker account")
    login(client, e, "s3cret-passphrase")
    r = client.post("/api/v1/auth/login", json={"email": e, "password": "different-long-pass"})
    assert r.status_code == 401


def test_pre_registering_someone_elses_address_does_not_give_the_attacker_access(client):
    victim = email("victim")
    signup_only(client, "Mallory", victim, "attacker-chosen-pass")  # attacker can't open the victim's mailbox

    r = client.post("/api/v1/auth/login", json={"email": victim, "password": "attacker-chosen-pass"})
    assert r.status_code == 403  # never verified, so never in

    # the real owner signs up later: that overwrites the unverified account, so the attacker's password dies
    signup_only(client, "Real Owner", victim, "my-private-passphrase-9")
    verify_email(client, victim)
    login(client, victim, "my-private-passphrase-9")
    r = client.post("/api/v1/auth/login", json={"email": victim, "password": "attacker-chosen-pass"})
    assert r.status_code == 401


# ---------------------------------------------------------------- passwords

def test_weak_passwords_are_rejected_on_the_server(client):
    e = email("weak")
    for pw in ["short1", "password123456", "Password2024!!", "aaaaaaaaaaaa", "1234567890123", "qwertyuiop12"]:
        r = client.post("/api/v1/auth/signup", json={"name": "Weak Tester", "email": e, "password": pw})
        assert r.status_code == 400, pw
        assert r.json()["code"] == "WEAK_PASSWORD", pw
    # built from the user's own name / email
    r = client.post("/api/v1/auth/signup", json={"name": "Priyanka Sharma", "email": e, "password": "priyanka-2026-ok"})
    assert r.status_code == 400
    assert r.json()["code"] == "WEAK_PASSWORD"
    assert CAPTURED.to(e) == [], "no account, no email"


def test_changing_the_password_cancels_other_sessions_and_notifies_the_owner(client):
    e = email("change")
    old_session = signup(client, "Chan Ge", e, "first-long-passphrase")
    other_device = login(client, e, "first-long-passphrase")

    # wrong current password and a weak new one are both refused
    r = client.post("/api/v1/me/password", headers=bearer(old_session),
                    json={"currentPassword": "not-my-password", "newPassword": "second-long-passphrase"})
    assert r.status_code == 400 and r.json()["code"] == "WRONG_PASSWORD"
    r = client.post("/api/v1/me/password", headers=bearer(old_session),
                    json={"currentPassword": "first-long-passphrase", "newPassword": "password1234"})
    assert r.status_code == 400 and r.json()["code"] == "WEAK_PASSWORD"

    r = client.post("/api/v1/me/password", headers=bearer(old_session),
                    json={"currentPassword": "first-long-passphrase", "newPassword": "second-long-passphrase"})
    assert r.status_code == 200
    fresh = r.json()["token"]

    assert client.get("/api/v1/me", headers=bearer(old_session)).status_code == 401
    assert client.get("/api/v1/me", headers=bearer(other_device)).status_code == 401
    assert client.get("/api/v1/me", headers=bearer(fresh)).status_code == 200
    assert CAPTURED.sent_to(e, "password was changed")
    login(client, e, "second-long-passphrase")


def test_password_reset_ends_every_session_and_works_once(client):
    e = email("reset")
    session = signup(client, "Re Set", e, "old-long-passphrase")

    post_json(client, "/api/v1/auth/forgot-password", {"email": e}, 202)
    post_json(client, "/api/v1/auth/forgot-password", {"email": email("nobody")}, 202)  # same answer for unknown emails
    token = CAPTURED.token_in(e, "Reset your Job Tracker password")
    assert not _reset_token_stored(token), "raw token is never stored"

    # a weak replacement is refused and does not burn the link
    post_json(client, "/api/v1/auth/reset-password", {"token": token, "password": "password123456"}, 400)
    body = {"token": token, "password": "brand-new-passphrase"}
    post_json(client, "/api/v1/auth/reset-password", body, 204)
    post_json(client, "/api/v1/auth/reset-password", body, 400)  # single use

    assert client.get("/api/v1/me", headers=bearer(session)).status_code == 401
    login(client, e, "brand-new-passphrase")
    assert CAPTURED.sent_to(e, "password was changed")


# ---------------------------------------------------------------- sessions & activity

def test_log_out_everywhere_cancels_all_tokens(client):
    e = email("everywhere")
    laptop = signup(client, "Every Where", e, "long-secure-passphrase")
    extension = login(client, e, "long-secure-passphrase")

    assert client.post("/api/v1/me/sessions/revoke", headers=bearer(laptop)).status_code == 204
    assert client.get("/api/v1/applications", headers=bearer(laptop)).status_code == 401
    assert client.get("/api/v1/applications", headers=bearer(extension)).status_code == 401
    again = login(client, e, "long-secure-passphrase")
    assert client.get("/api/v1/applications", headers=bearer(again)).status_code == 200


def test_security_activity_is_recorded_for_the_owner_only(client):
    e = email("audit")
    token = signup(client, "Aud It", e, "long-secure-passphrase")
    client.post("/api/v1/auth/login", json={"email": e, "password": "wrong-long-passphrase"})

    r = client.get("/api/v1/me/security-events", headers=bearer(token))
    assert r.status_code == 200
    types = {ev["type"] for ev in r.json()}
    assert {"SIGNUP", "EMAIL_VERIFIED", "LOGIN", "LOGIN_FAILED"} <= types

    other = new_user_token(client)
    r = client.get("/api/v1/me/security-events", headers=bearer(other))
    assert "LOGIN_FAILED" not in {ev["type"] for ev in r.json()}


def test_tokens_stop_working_when_the_account_is_deleted(client):
    token = new_user_token(client)
    assert client.delete("/api/v1/me", headers=bearer(token)).status_code == 200
    assert client.get("/api/v1/me", headers=bearer(token)).status_code == 401


# ---------------------------------------------------------------- misc

def test_rejects_missing_or_forged_tokens_and_bad_input(client):
    assert client.get("/api/v1/applications").status_code == 401
    assert client.get("/api/v1/applications", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401
    # a token signed with some other key
    forged = ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIwMDAwMDAwMC0wMDAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDAiLCJ2ZXIiOjAsImlzcyI6ImpvYnRyYWNrZXIifQ"
              ".AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
    assert client.get("/api/v1/applications", headers={"Authorization": "Bearer " + forged}).status_code == 401

    r = client.post("/api/v1/auth/signup", json={"name": "", "email": "not-an-email", "password": ""})
    assert r.status_code == 400
    assert r.json()["code"] == "VALIDATION_FAILED"


def test_google_login_is_disabled_without_client_id(client):
    r = client.post("/api/v1/auth/google", json={"idToken": "x"})
    assert r.status_code == 503
    assert r.json()["code"] == "GOOGLE_NOT_CONFIGURED"


def test_responses_carry_security_headers(client):
    token = new_user_token(client)
    h = client.get("/api/v1/me", headers=bearer(token)).headers
    assert h["X-Content-Type-Options"] == "nosniff"
    assert h["X-Frame-Options"] == "DENY"
    assert h["Referrer-Policy"] == "no-referrer"
    assert h["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert "Permissions-Policy" in h
    assert "no-store" in h["Cache-Control"]


# ---------------------------------------------------------------- additions for the Python port

def test_validation_errors_use_bean_validation_wording(client):
    r = client.post("/api/v1/auth/signup", json={"name": "", "email": "not-an-email", "password": ""})
    errors = r.json()["errors"]
    assert errors == {"name": "must not be blank", "email": "must be a well-formed email address", "password": "must not be blank"}
    r = client.post("/api/v1/auth/login", json={"email": "a@example.com"})
    assert r.json()["errors"] == {"password": "must not be blank"}
    r = client.post("/api/v1/auth/google", json={})
    assert r.json()["errors"] == {"idToken": "must not be blank"}
    assert client.post("/api/v1/auth/login").json()["code"] == "BAD_REQUEST"  # no body at all


def test_auth_response_shape(client):
    e = email("shape")
    signup_only(client, "Sha Pe", e, "long-secure-passphrase")
    verify_email(client, e)
    body = client.post("/api/v1/auth/login", json={"email": e, "password": "long-secure-passphrase"}).json()
    assert set(body) == {"token", "expiresAt", "user"}
    assert body["expiresAt"].endswith("Z")
    assert set(body["user"]) == {"id", "name", "email", "profileImage", "hasPassword", "googleLinked", "emailVerified", "createdAt"}
    assert body["user"]["hasPassword"] is True and body["user"]["googleLinked"] is False


def test_password_hashes_use_springs_format_and_old_hashes_still_work(client):
    e = email("hash")
    signup(client, "Ha Sh", e, "long-secure-passphrase")
    with session_scope() as db:
        u = db.scalars(select(User).where(User.email == e)).one()
        assert u.password_hash.startswith("{bcrypt}$2a$10$")
        # a hash written by the Java backend (Spring BCryptPasswordEncoder, "long-secure-passphrase")
        import bcrypt
        u.password_hash = "{bcrypt}" + bcrypt.hashpw(b"long-secure-passphrase", bcrypt.gensalt(10, prefix=b"2a")).decode()
    login(client, e, "long-secure-passphrase")


class FakeGoogle:
    def __init__(self, user: GoogleUser):
        self.user = user

    def verify(self, id_token: str) -> GoogleUser:
        if id_token != "good-token":
            raise ApiError(401, "INVALID_GOOGLE_TOKEN", "Google sign-in could not be verified")
        return self.user


@pytest.fixture()
def fake_google():
    def install(user: GoogleUser):
        google.set_verifier(FakeGoogle(user))
    yield install
    google.set_verifier(None)


def test_google_sign_in_creates_an_account_and_takes_over_an_unverified_one(client, fake_google):
    e = email("goog")
    signup_only(client, "Mallory", e, "attacker-chosen-pass")  # someone pre-registered the address
    fake_google(GoogleUser(sub="sub-" + e, email=e, email_verified=True, name="Real Owner", picture="https://img.example/p.png"))

    assert client.post("/api/v1/auth/google", json={"idToken": "bad"}).json()["code"] == "INVALID_GOOGLE_TOKEN"
    r = client.post("/api/v1/auth/google", json={"idToken": "good-token"})
    assert r.status_code == 200, r.text
    user = r.json()["user"]
    assert user["googleLinked"] is True and user["emailVerified"] is True
    assert user["hasPassword"] is False  # the pre-registered password was dropped
    assert user["profileImage"] == "https://img.example/p.png"
    assert client.post("/api/v1/auth/login", json={"email": e, "password": "attacker-chosen-pass"}).status_code == 401

    # signing in again finds the same account by its Google id
    again = client.post("/api/v1/auth/google", json={"idToken": "good-token"}).json()
    assert again["user"]["id"] == user["id"]


def test_google_sign_in_requires_a_verified_google_email(client, fake_google):
    fake_google(GoogleUser(sub="unverified", email="x@example.com", email_verified=False, name=None, picture=None))
    r = client.post("/api/v1/auth/google", json={"idToken": "good-token"})
    assert r.status_code == 401 and r.json()["code"] == "EMAIL_NOT_VERIFIED"


def test_the_real_verifier_refuses_garbage_when_configured():
    v = google.GoogleTokenVerifier(client_id="client.apps.googleusercontent.com")
    with pytest.raises(ApiError) as ex:
        v.verify("not-a-jwt")
    assert ex.value.status == 401 and ex.value.code == "INVALID_GOOGLE_TOKEN"
