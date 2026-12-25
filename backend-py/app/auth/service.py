"""Account lifecycle: signup with email verification, login with lockout, Google sign-in, password reset.

Design rules: responses never reveal whether an email has an account; secrets are stored only as hashes;
every credential change cancels existing sessions (token version).
"""
from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from datetime import timedelta

import bcrypt
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.auth import google
from app.auth.schemas import AuthResponse, SignupRequest
from app.db import utcnow
from app.errors import ApiError
from app.mail import auth_emails
from app.mail.auth_emails import Message
from app.mail.mailer import get_mailer
from app.models import EmailVerificationToken, PasswordResetToken, User
from app.security import audit as audit_types
from app.security import password_policy, request_info, tokens
from app.security.audit import audit
from app.security.rate_limiter import limiter
from app.users.schemas import UserDto

log = logging.getLogger(__name__)

VERIFY_TOKEN_TTL = timedelta(hours=24)
RESET_TOKEN_TTL = timedelta(minutes=30)

# Login: 5 wrong passwords for one email (or 30 from one address) in 15 minutes locks further attempts until the window passes.
LOGIN_MAX_PER_EMAIL = 5
LOGIN_MAX_PER_IP = 30
LOGIN_WINDOW = timedelta(minutes=15)

MAIL_MAX_PER_HOUR = 5
HOUR = timedelta(hours=1)


# ---------------------------------------------------------------- password hashing
# Stored in Spring's delegating format "{bcrypt}$2a$10$...", so hashes written by the Java backend keep working and
# the other way round.

BCRYPT_PREFIX = "{bcrypt}"
BCRYPT_COST = 10


def hash_password(raw: str) -> str:
    h = bcrypt.hashpw(raw.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_COST)).decode("ascii")
    if h.startswith("$2b$"):
        h = "$2a$" + h[4:]  # same algorithm; $2a$ is what Spring writes
    return BCRYPT_PREFIX + h


def password_matches(raw: str | None, stored: str | None) -> bool:
    if raw is None or stored is None:
        return False
    h = stored[len(BCRYPT_PREFIX):] if stored.startswith(BCRYPT_PREFIX) else stored
    pw = raw.encode("utf-8")
    if len(pw) > 72:
        return False  # bcrypt only looks at 72 bytes; never accept a longer password that happens to share them
    try:
        return bcrypt.checkpw(pw, h.encode("ascii"))
    except ValueError:
        return False


_dummy_hash: str | None = None


def _dummy() -> str:
    """Used to spend the same time on unknown emails as on wrong passwords."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password("timing-equaliser-not-a-password")
    return _dummy_hash


# ---------------------------------------------------------------- helpers

def normalize_email(email: str | None) -> str | None:
    return None if email is None else email.strip().lower()


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)  # 32 random bytes, base64url without padding


def find_by_email(db: Session, email: str | None) -> User | None:
    if email is None:
        return None
    return db.scalars(select(User).where(func.lower(User.email) == func.lower(email))).first()


def respond(user: User) -> AuthResponse:
    t = tokens.issue(user)
    return AuthResponse(token=t.value, expires_at=t.expires_at, user=UserDto.of(user))


def deliver(to: str, m: Message) -> None:
    """A mail failure must never break (or, by erroring, reveal anything about) the request; users can resend."""
    try:
        get_mailer().send(to, m.subject, m.body)
    except Exception as e:  # noqa: BLE001
        log.error('Could not send "%s" email: %r', m.subject, e)


def _invalidate_verify_tokens(db: Session, user_id: uuid.UUID) -> None:
    db.execute(update(EmailVerificationToken)
               .where(EmailVerificationToken.user_id == user_id, EmailVerificationToken.used_at.is_(None))
               .values(used_at=func.now()))


def _invalidate_reset_tokens(db: Session, user_id: uuid.UUID) -> None:
    db.execute(update(PasswordResetToken)
               .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
               .values(used_at=func.now()))


# ---------------------------------------------------------------- signup & email verification

def signup(db: Session, req: SignupRequest) -> None:
    """Always completes the same way (the endpoint answers 202). New email: account created + verification mail.
    Existing verified account: a "you already have an account" mail instead. Existing UNVERIFIED account: it is
    overwritten with the latest signup, so nobody can pre-register someone else's address with a password they know."""
    limiter.consume("signup:ip:" + request_info.ip(), 10, HOUR)
    email = normalize_email(req.email)
    password_policy.validate(req.password, email, req.name)
    pw_hash = hash_password(req.password)  # always computed, so timing doesn't reveal existing accounts

    existing = find_by_email(db, email)
    if existing is not None and existing.email_verified:
        _send_already_registered(existing)
        return
    user = existing if existing is not None else User(email_verified=False, token_version=0)
    user.email = email
    user.name = req.name.strip()
    user.password_hash = pw_hash
    if existing is not None:
        user.token_version = user.token_version + 1
    else:
        db.add(user)
    db.flush()
    if existing is None:
        audit.record(db, user.id, audit_types.SIGNUP)
    _send_verification(db, user)


def verify_email(db: Session, token: str) -> None:
    limiter.consume("verify:ip:" + request_info.ip(), 30, HOUR)
    t = db.scalars(select(EmailVerificationToken).where(EmailVerificationToken.token_hash == sha256(token))).first()
    if t is None or t.used_at is not None or not t.expires_at > utcnow():
        raise ApiError.bad_request("INVALID_VERIFICATION_TOKEN", "This confirmation link is invalid or has expired")
    user = db.get(User, t.user_id)
    if user is None:
        raise ApiError.not_found("User")
    user.email_verified = True
    db.flush()
    _invalidate_verify_tokens(db, user.id)
    audit.record(db, user.id, audit_types.EMAIL_VERIFIED)


def resend_verification(db: Session, raw_email: str) -> None:
    """Same answer whether or not the address exists."""
    limiter.consume("resend:ip:" + request_info.ip(), 10, HOUR)
    user = find_by_email(db, normalize_email(raw_email))
    if user is not None and not user.email_verified:
        _send_verification(db, user)


def _send_verification(db: Session, user: User) -> None:
    # at most 5 emails per address per hour, silently, so the endpoint can't be used to flood someone's inbox
    if not limiter.try_consume("mail:" + user.email, MAIL_MAX_PER_HOUR, HOUR):
        return
    _invalidate_verify_tokens(db, user.id)
    token = new_token()
    db.add(EmailVerificationToken(user_id=user.id, token_hash=sha256(token), expires_at=utcnow() + VERIFY_TOKEN_TTL))
    db.flush()
    deliver(user.email, auth_emails.verify_email(user.name, token))


def _send_already_registered(user: User) -> None:
    if not limiter.try_consume("mail:" + user.email, MAIL_MAX_PER_HOUR, HOUR):
        return
    deliver(user.email, auth_emails.already_registered(user.name))


# ---------------------------------------------------------------- login

def login(db: Session, raw_email: str, password: str) -> AuthResponse:
    email = normalize_email(raw_email)
    ip = request_info.ip()
    limiter.assert_below("login:email:" + email, LOGIN_MAX_PER_EMAIL, LOGIN_WINDOW)
    limiter.assert_below("login:ip:" + ip, LOGIN_MAX_PER_IP, LOGIN_WINDOW)

    user = find_by_email(db, email)
    stored = user.password_hash if user is not None and user.password_hash is not None else _dummy()
    ok = password_matches(password, stored) and user is not None and user.password_hash is not None
    if not ok:
        limiter.record("login:email:" + email, LOGIN_WINDOW)
        limiter.record("login:ip:" + ip, LOGIN_WINDOW)
        if user is not None:
            audit.record_detached(user.id, audit_types.LOGIN_FAILED)
        raise ApiError(401, "INVALID_CREDENTIALS", "Email or password is incorrect")
    # Only someone who knows the password learns that the email is still unconfirmed.
    if not user.email_verified:
        raise ApiError(403, "EMAIL_NOT_VERIFIED", "Confirm your email address first. Check your inbox for the link.")
    limiter.clear("login:email:" + email)
    audit.record_detached(user.id, audit_types.LOGIN)
    return respond(user)


def login_with_google(db: Session, id_token: str) -> AuthResponse:
    limiter.consume("google:ip:" + request_info.ip(), 30, LOGIN_WINDOW)
    g = google.get_verifier().verify(id_token)
    if not g.email_verified or g.email is None:
        raise ApiError(401, "EMAIL_NOT_VERIFIED", "Your Google account's email address isn't verified")
    user = db.scalars(select(User).where(User.google_sub == g.sub)).first()
    if user is None:
        user = find_by_email(db, g.email)
        if user is not None:
            # Linking Google to an account whose email was never confirmed: drop any password set at signup
            # (it may belong to someone who pre-registered this address).
            if not user.email_verified:
                user.password_hash = None
                user.token_version = user.token_version + 1
            user.google_sub = g.sub
    if user is None:
        user = User(email=normalize_email(g.email), name=g.name, google_sub=g.sub, email_verified=False, token_version=0)
        db.add(user)
    user.email_verified = True  # Google has verified the address
    if user.profile_image is None:
        user.profile_image = g.picture
    db.flush()
    audit.record(db, user.id, audit_types.LOGIN_GOOGLE)
    return respond(user)


# ---------------------------------------------------------------- password reset

def request_password_reset(db: Session, raw_email: str) -> None:
    """Always succeeds from the caller's view so the endpoint can't be used to discover accounts."""
    limiter.consume("forgot:ip:" + request_info.ip(), 10, HOUR)
    user = find_by_email(db, normalize_email(raw_email))
    if user is None:
        return
    if not limiter.try_consume("mail:" + user.email, MAIL_MAX_PER_HOUR, HOUR):
        return
    token = new_token()
    db.add(PasswordResetToken(user_id=user.id, token_hash=sha256(token), expires_at=utcnow() + RESET_TOKEN_TTL))
    db.flush()
    deliver(user.email, auth_emails.password_reset(user.name, token))
    audit.record(db, user.id, audit_types.PASSWORD_RESET_REQUESTED)


def reset_password(db: Session, token: str, new_password: str) -> None:
    limiter.consume("reset:ip:" + request_info.ip(), 20, HOUR)
    t = db.scalars(select(PasswordResetToken).where(PasswordResetToken.token_hash == sha256(token))).first()
    if t is None or t.used_at is not None or not t.expires_at > utcnow():
        raise ApiError.bad_request("INVALID_RESET_TOKEN", "This reset link is invalid or has expired")
    user = db.get(User, t.user_id)
    if user is None:
        raise ApiError.not_found("User")
    password_policy.validate(new_password, user.email, user.name)
    user.password_hash = hash_password(new_password)
    user.email_verified = True  # the reset link went to this mailbox, which proves ownership
    user.token_version = user.token_version + 1  # signs out every device
    db.flush()
    _invalidate_reset_tokens(db, user.id)
    _invalidate_verify_tokens(db, user.id)
    limiter.clear("login:email:" + user.email)
    audit.record(db, user.id, audit_types.PASSWORD_RESET)
    deliver(user.email, auth_emails.password_changed(user.name))
