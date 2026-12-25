"""Records security-relevant events for the account owner to review."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import session_scope
from app.models import AuditEvent
from app.security import request_info

log = logging.getLogger("audit")

SIGNUP = "SIGNUP"
EMAIL_VERIFIED = "EMAIL_VERIFIED"
LOGIN = "LOGIN"
LOGIN_GOOGLE = "LOGIN_GOOGLE"
LOGIN_FAILED = "LOGIN_FAILED"
PASSWORD_RESET_REQUESTED = "PASSWORD_RESET_REQUESTED"
PASSWORD_RESET = "PASSWORD_RESET"
PASSWORD_CHANGED = "PASSWORD_CHANGED"
SESSIONS_REVOKED = "SESSIONS_REVOKED"
DATA_EXPORTED = "DATA_EXPORTED"
GMAIL_CONNECTED = "GMAIL_CONNECTED"
GMAIL_DISCONNECTED = "GMAIL_DISCONNECTED"


@dataclass(frozen=True)
class Entry:
    id: uuid.UUID
    type: str
    ip: str | None
    device: str | None
    at: datetime


class AuditService:

    def record(self, db: Session, user_id: uuid.UUID, type_: str) -> None:
        """Joins the caller's transaction (needed when the user row itself was created in that same transaction)."""
        self._write(db, user_id, type_)

    def record_detached(self, user_id: uuid.UUID, type_: str) -> None:
        """Own transaction, kept even if the caller's transaction rolls back (e.g. failed logins)."""
        with session_scope() as db:
            self._write(db, user_id, type_)

    @staticmethod
    def _write(db: Session, user_id: uuid.UUID, type_: str) -> None:
        ip = request_info.ip()
        log.info("%s userId=%s ip=%s", type_, user_id, ip)
        db.add(AuditEvent(user_id=user_id, event_type=type_, ip_address=ip, user_agent=request_info.user_agent()))

    @staticmethod
    def recent(db: Session, user_id: uuid.UUID) -> list[Entry]:
        rows = db.scalars(select(AuditEvent).where(AuditEvent.user_id == user_id)
                          .order_by(AuditEvent.created_at.desc()).limit(30))
        return [Entry(e.id, e.event_type, e.ip_address, e.user_agent, e.created_at) for e in rows]


audit = AuditService()
