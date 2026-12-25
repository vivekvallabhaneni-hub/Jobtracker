"""Reads new hiring-related mail from the connected Gmail and hands each message to the processor.

Only candidate mail is requested (a Gmail search for hiring words, minus promotions/social/sent/spam), messages already
seen are skipped, and they are processed oldest first so a confirmation, an interview invite and a rejection that
arrive together are applied in the order they happened. Each message is its own transaction: one bad message never
undoes the others.
"""
from __future__ import annotations

import logging
import threading
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import session_scope, utcnow
from app.errors import ApiError
from app.gmail import processor
from app.gmail.cipher import get_cipher
from app.gmail.client import AuthError, GmailMessage, get_client
from app.gmail.connection import account_of
from app.gmail.processor import Result
from app.jsonutil import ApiModel
from app.models import Application, ConnectedAccount, EmailMessage

log = logging.getLogger("app.gmail.sync")

MAX_LISTED = 500
MAX_NEW_PER_RUN = 100
KEYWORDS = ('(application OR applied OR applying OR interview OR candidate OR candidature OR shortlisted OR '
            'assessment OR offer OR hiring OR recruitment OR recruiter OR position OR opportunity OR "your profile")')
# Job boards often file their "application sent" mail under Promotions or Social, so those tabs are searched for them only.
TABS = "{from:linkedin.com from:naukri.com from:indeed.com from:indeedemail.com (-category:promotions -category:social)}"


class Summary(ApiModel):
    checked: int
    created: int
    updated: int
    needs_review: int
    ignored: int
    failed: int
    more_to_come: bool


_running: set[uuid.UUID] = set()
_running_lock = threading.Lock()


def reconnect() -> ApiError:
    return ApiError(409, "GMAIL_RECONNECT_NEEDED", "Gmail access expired or was removed. Connect Gmail again.")


def sync(user_id: uuid.UUID) -> Summary:
    with session_scope() as db:
        account = account_of(db, user_id)
        if account is None:
            raise ApiError(409, "GMAIL_NOT_CONNECTED", "Gmail is not connected")
        if account.connection_status != ConnectedAccount.ACTIVE:
            raise reconnect()
    with _running_lock:
        if user_id in _running:
            raise ApiError(409, "GMAIL_SYNC_RUNNING", "Already checking your inbox, try again in a moment")
        _running.add(user_id)
    try:
        return _run(user_id)
    finally:
        with _running_lock:
            _running.discard(user_id)


def _run(user_id: uuid.UUID) -> Summary:
    started_at = utcnow()
    created = updated = review = ignored = failed = 0
    fetched: list[GmailMessage] = []
    client = get_client()
    with session_scope() as db:
        account = account_of(db, user_id)
        account_id, mailbox = account.id, account.provider_email
        try:
            token = _access_token(account)
            ids = client.search(token, _query(db, user_id, account), MAX_LISTED)
            known = set(db.scalars(select(EmailMessage.provider_message_id).where(
                EmailMessage.user_id == user_id, EmailMessage.provider_message_id.in_(ids))).all()) if ids else set()
            fresh = [i for i in ids if i not in known]
            more = len(fresh) > MAX_NEW_PER_RUN or len(ids) >= MAX_LISTED
            for message_id in fresh[:MAX_NEW_PER_RUN]:
                try:
                    fetched.append(client.fetch(token, message_id))
                except AuthError:
                    raise
                except Exception as e:  # noqa: BLE001
                    failed += 1
                    log.warning("Could not read Gmail message for user %s: %s", user_id, e)
        except AuthError:
            account.connection_status = ConnectedAccount.EXPIRED
            db.commit()
            raise reconnect()

    fetched.sort(key=lambda m: m.received_at)
    for msg in fetched:
        try:
            with session_scope() as db:
                result = processor.process(db, user_id, account_id, mailbox, msg)
            if result == Result.CREATED:
                created += 1
            elif result in (Result.UPDATED, Result.LOGGED):
                updated += 1
            elif result == Result.REVIEW:
                review += 1
            else:
                ignored += 1
        except IntegrityError:
            pass  # another run stored the same message first: nothing to do
        except Exception as e:  # noqa: BLE001
            failed += 1
            log.warning("Could not process Gmail message for user %s: %s", user_id, e)

    if not more and failed == 0:
        with session_scope() as db:
            account = account_of(db, user_id)
            if account is not None:
                account.last_synced_at = started_at
    return Summary(checked=len(fetched), created=created, updated=updated, needs_review=review, ignored=ignored, failed=failed,
                   more_to_come=more)


def _query(db, user_id: uuid.UUID, account: ConnectedAccount) -> str:
    """Hiring-related mail since the last check (first time: since a little before the user's earliest application, at
    most 90 days back; with no applications yet, the last 90 days, so past "application received" emails become
    applications)."""
    now = utcnow()
    if account.last_synced_at is not None:
        after = account.last_synced_at - timedelta(hours=6)  # overlap: already-seen mail is skipped by ID
    else:
        earliest = db.scalar(select(Application.application_date).where(Application.user_id == user_id, Application.archived_at.is_(None))
                             .order_by(Application.application_date.asc()).limit(1))
        after = (earliest or now - timedelta(days=90)) - timedelta(days=2)
        oldest, newest = now - timedelta(days=90), now - timedelta(days=14)
        after = max(after, oldest)
        after = min(after, newest)
    return f"after:{int(after.timestamp())} -in:sent -in:spam -in:trash {TABS} {KEYWORDS}"


def _access_token(account: ConnectedAccount) -> str:
    cipher = get_cipher()
    if account.access_token_encrypted and account.token_expiry and account.token_expiry > utcnow() + timedelta(seconds=60):
        return cipher.decrypt(account.access_token_encrypted)
    t = get_client().refresh(cipher.decrypt(account.refresh_token_encrypted))
    account.access_token_encrypted = cipher.encrypt(t.access_token)
    account.token_expiry = t.expires_at
    if t.refresh_token:
        account.refresh_token_encrypted = cipher.encrypt(t.refresh_token)
    return t.access_token


def sync_all() -> None:
    """Background sync for every connected user; one user's failure never stops the others."""
    with session_scope() as db:
        user_ids = list(db.scalars(select(ConnectedAccount.user_id).where(
            ConnectedAccount.provider == ConnectedAccount.GMAIL, ConnectedAccount.connection_status == ConnectedAccount.ACTIVE)).all())
    for uid in user_ids:
        try:
            sync(uid)
        except Exception as e:  # noqa: BLE001
            log.warning("Background Gmail sync failed for user %s: %s", uid, e)
