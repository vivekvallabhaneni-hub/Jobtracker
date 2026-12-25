"""Connecting and disconnecting the user's Gmail (OAuth authorization-code flow, read-only scope)."""
from __future__ import annotations

import logging
import os
import time
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.gmail.cipher import get_cipher
from app.gmail.client import AuthError, get_client
from app.jsonutil import ApiModel, UtcDateTime
from app.models import AuditEvent, ConnectedAccount, EmailMessage
from app.security import request_info

log = logging.getLogger("app.gmail.connection")
STATE_TTL_SECONDS = 600


class Status(ApiModel):
    configured: bool
    connected: bool
    state: str
    email: str | None
    last_synced_at: UtcDateTime | None
    needs_review: int


def account_of(db: Session, user_id: uuid.UUID) -> ConnectedAccount | None:
    return db.scalar(select(ConnectedAccount).where(ConnectedAccount.user_id == user_id, ConnectedAccount.provider == ConnectedAccount.GMAIL))


def status(db: Session, user_id: uuid.UUID) -> Status:
    a = account_of(db, user_id)
    review = db.scalar(select(func.count()).select_from(EmailMessage).where(
        EmailMessage.user_id == user_id, EmailMessage.processing_status == EmailMessage.NEEDS_REVIEW)) or 0
    return Status(configured=get_client().configured(), connected=a is not None, state=a.connection_status if a else "NONE",
                  email=a.provider_email if a else None, last_synced_at=a.last_synced_at if a else None, needs_review=review)


def authorization_url(user_id: uuid.UUID) -> str:
    """The Google consent-screen address. The signed state ties the later callback to this user and expires after 10 minutes."""
    client = get_client()
    if not client.configured():
        raise ApiError(503, "GMAIL_NOT_CONFIGURED", "Gmail connection is not set up on this server yet")
    payload = f"{user_id}.{int(time.time()) + STATE_TTL_SECONDS}.{os.urandom(8).hex()}"
    return client.authorization_url(payload + "~" + get_cipher().sign(payload))


def complete(db: Session, code: str, state: str) -> uuid.UUID:
    """Called when Google sends the browser back with a code. Returns the user the connection was made for."""
    user_id = _user_from_state(state)
    client, cipher = get_client(), get_cipher()
    try:
        t = client.exchange_code(code)
        email = client.profile_email(t.access_token)
    except AuthError:
        raise ApiError(400, "GMAIL_AUTH_FAILED", "Google did not accept the connection")
    if not t.refresh_token or not t.refresh_token.strip():
        raise ApiError(400, "GMAIL_NO_REFRESH_TOKEN",
                       "Google did not allow offline access. Remove Job Tracker from your Google account permissions and connect again.")
    a = account_of(db, user_id)
    if a is None:
        a = ConnectedAccount(user_id=user_id, provider=ConnectedAccount.GMAIL)
        db.add(a)
    same_mailbox = a.provider_email is not None and email.lower() == a.provider_email.lower()
    a.provider_account_id = email.lower()
    a.provider_email = email
    a.access_token_encrypted = cipher.encrypt(t.access_token)
    a.refresh_token_encrypted = cipher.encrypt(t.refresh_token)
    a.token_expiry = t.expires_at
    a.scopes = t.scope
    a.connection_status = ConnectedAccount.ACTIVE
    if not same_mailbox:
        a.last_synced_at = None  # a different mailbox: start from the beginning
    db.flush()
    _audit(db, user_id, "GMAIL_CONNECTED")
    return user_id


def disconnect(db: Session, user_id: uuid.UUID) -> None:
    """Removes the tokens (after telling Google to revoke them) and every email record we kept. Application timelines stay."""
    a = account_of(db, user_id)
    if a is None:
        return
    try:
        get_client().revoke(get_cipher().decrypt(a.refresh_token_encrypted))
    except Exception as e:  # noqa: BLE001 - best effort
        log.warning("Could not revoke Google token for user %s: %s", user_id, e)
    db.delete(a)  # email_messages and their mappings are removed by the database (ON DELETE CASCADE)
    db.flush()
    _audit(db, user_id, "GMAIL_DISCONNECTED")


def _audit(db: Session, user_id: uuid.UUID, event_type: str) -> None:
    ip = request_info.ip()
    db.add(AuditEvent(user_id=user_id, event_type=event_type, ip_address=None if ip == "unknown" else ip[:64],
                      user_agent=request_info.user_agent()))
    logging.getLogger("audit").info("%s userId=%s ip=%s", event_type, user_id, ip)


def _user_from_state(state: str) -> uuid.UUID:
    try:
        cut = state.rindex("~")
        payload, signature = state[:cut], state[cut + 1:]
        if not get_cipher().verify_signature(payload, signature):
            raise ValueError("bad signature")
        parts = payload.split(".")
        if int(parts[1]) < int(time.time()):
            raise ValueError("expired")
        return uuid.UUID(parts[0])
    except (ValueError, IndexError):
        raise ApiError(400, "GMAIL_BAD_STATE", "This connection link is invalid or expired. Start again from Settings.")
