"""Creating an application from an email (Gmail, no extension needed)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app import companies
from app.enums import ApplicationStatus, CaptureSource, EventSource, EventType, Platform
from app.models import Application, ApplicationEvent

UNKNOWN_TITLE = "Role not detected"  # same placeholder as app.applications.service


def _cut(s: str | None, n: int) -> str | None:
    return s if s is None or len(s) <= n else s[:n]


def create_from_email(db: Session, user_id: uuid.UUID, company_name: str, job_title: str | None, platform: Platform,
                      source_site: str | None, applied_at: datetime, from_whom: str | None) -> Application:
    """The role may be unknown: the application is then flagged so the dashboard asks for it. Returns the new
    application so the caller can link the email to it."""
    missing_title = not (job_title or "").strip()
    a = Application(user_id=user_id, company=companies.find_or_create(db, company_name),
                    job_title=UNKNOWN_TITLE if missing_title else _cut(job_title.strip(), 255), needs_title=missing_title,
                    needs_company=False, platform=platform, source_site=(source_site or "").strip() or None,
                    application_date=applied_at, current_status=ApplicationStatus.APPLIED, capture_source=CaptureSource.EMAIL,
                    enrichment_attempts=0)
    db.add(a)
    db.flush()
    first = ApplicationEvent.of(a.id, EventType.APPLIED, EventSource.EMAIL, f"Application found in your Gmail (email from {_cut(from_whom, 120)})")
    first.to_status = ApplicationStatus.APPLIED
    first.event_date = applied_at
    db.add(first)
    db.flush()
    return a
