"""Lists the emails the app read and lets the user settle the ones it was not sure about: link to an application,
create a new application from the email, or dismiss it."""
from __future__ import annotations

import re
import uuid
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import utcnow
from app.enums import ApplicationStatus, Platform
from app.errors import ApiError
from app.gmail import confirmation_parser, senders
from app.gmail.applications import create_from_email
from app.gmail.connection import account_of
from app.gmail.processor import link
from app.jsonutil import ApiModel, UtcDateTime
from app.models import Application, ApplicationEmailMapping, EmailMessage


class ApplicationRef(ApiModel):
    id: uuid.UUID
    company_name: str
    job_title: str
    status: ApplicationStatus


class Candidate(ApiModel):
    application_id: uuid.UUID
    company_name: str
    job_title: str
    status: ApplicationStatus
    score: float


class Suggestion(ApiModel):
    """What the email seems to say, to pre-fill "create an application from this email". Fields may be null."""
    company_name: str | None
    job_title: str | None
    platform: Platform


class EmailItem(ApiModel):
    id: uuid.UUID
    sender_name: str | None
    sender: str | None
    sender_domain: str | None
    subject: str | None
    snippet: str | None
    received_at: UtcDateTime | None
    classification: str | None
    suggested_status: ApplicationStatus | None
    confidence: float | None
    reason: str | None
    state: str
    application: ApplicationRef | None
    candidates: list[Candidate]
    gmail_url: str | None
    suggestion: Suggestion | None


def _ref(a: Application | None) -> ApplicationRef | None:
    return None if a is None else ApplicationRef(id=a.id, company_name=a.company.name, job_title=a.job_title, status=a.current_status)


def list_emails(db: Session, user_id: uuid.UUID, only_review: bool) -> list[EmailItem]:
    """only_review=True: just the ones waiting for the user; False: everything job-related we read (newest first)."""
    q = select(EmailMessage).where(EmailMessage.user_id == user_id)
    q = q.where(EmailMessage.processing_status == EmailMessage.NEEDS_REVIEW) if only_review else q.where(EmailMessage.processing_status != EmailMessage.IGNORED)
    rows = db.scalars(q.order_by(EmailMessage.received_at.desc()).limit(100)).all()
    if not rows:
        return []
    account = account_of(db, user_id)
    mailbox = account.provider_email if account else None
    apps = {a.id: a for a in db.scalars(select(Application).where(Application.user_id == user_id)).all()}
    by_email: dict[uuid.UUID, list[ApplicationEmailMapping]] = {}
    for m in db.scalars(select(ApplicationEmailMapping).where(ApplicationEmailMapping.email_message_id.in_([e.id for e in rows]))).all():
        by_email.setdefault(m.email_message_id, []).append(m)

    out = []
    for e in rows:
        ms = by_email.get(e.id, [])
        matched = next((r for r in (_ref(apps.get(m.application_id)) for m in ms
                                    if m.confirmation_status in (ApplicationEmailMapping.AUTO, ApplicationEmailMapping.CONFIRMED)) if r), None)
        waiting = e.processing_status == EmailMessage.NEEDS_REVIEW
        candidates = [Candidate(application_id=a.id, company_name=a.company.name, job_title=a.job_title, status=a.current_status,
                                score=float(m.matching_confidence))
                      for m in ms if waiting and m.confirmation_status == ApplicationEmailMapping.PENDING_USER and (a := apps.get(m.application_id))]
        out.append(EmailItem(
            id=e.id, sender_name=e.sender_name, sender=e.sender, sender_domain=e.sender_domain, subject=e.subject, snippet=e.snippet,
            received_at=e.received_at, classification=e.classification, suggested_status=e.suggested_status,
            confidence=None if e.classification_confidence is None else float(e.classification_confidence), reason=e.reason,
            state=e.processing_status, application=matched, candidates=candidates,
            gmail_url=gmail_link(mailbox, e.provider_thread_id, e.provider_message_id),
            suggestion=suggest(e) if waiting else None))
    return out


def _load_waiting(db: Session, user_id: uuid.UUID, email_id: uuid.UUID) -> EmailMessage:
    e = db.scalar(select(EmailMessage).where(EmailMessage.id == email_id, EmailMessage.user_id == user_id))
    if e is None:
        raise ApiError.not_found("Email")
    return e


def confirm(db: Session, user_id: uuid.UUID, email_id: uuid.UUID, application_id: uuid.UUID, status: ApplicationStatus | None) -> None:
    """The user says "this email is about that application" (optionally with the status they want it to set)."""
    e = _load_waiting(db, user_id, email_id)
    app = db.scalar(select(Application).where(Application.id == application_id, Application.user_id == user_id))
    if app is None:
        raise ApiError.not_found("Application")
    if e.processing_status != EmailMessage.NEEDS_REVIEW:
        raise ApiError.conflict("EMAIL_ALREADY_HANDLED", "This email has already been handled")
    target = status if status is not None else e.suggested_status
    found = False
    for m in db.scalars(select(ApplicationEmailMapping).where(ApplicationEmailMapping.email_message_id == e.id)).all():
        if m.application_id == app.id:
            m.confirmation_status = ApplicationEmailMapping.CONFIRMED
            found = True
        else:
            m.confirmation_status = ApplicationEmailMapping.REJECTED
    if not found:
        db.add(ApplicationEmailMapping(application_id=app.id, email_message_id=e.id, confirmation_status=ApplicationEmailMapping.CONFIRMED))
    e.processing_status = EmailMessage.MATCHED
    e.reviewed_at = utcnow()
    db.flush()
    link(db, app, e, target, e.classification_confidence, True)


def suggest(e: EmailMessage) -> Suggestion:
    """Only the sender, subject and snippet are kept, so the suggestion is read from those."""
    sender = senders.Sender(e.sender_name or "", e.sender or "", e.sender_domain or "")
    p = confirmation_parser.parse(sender, e.subject, e.snippet)
    if p is not None:
        return Suggestion(company_name=p.company, job_title=p.title, platform=p.platform)
    return Suggestion(company_name=None, job_title=None, platform=confirmation_parser.platform_of(sender.domain))


def create_from(db: Session, user_id: uuid.UUID, email_id: uuid.UUID, company_name: str, job_title: str | None,
                platform: Platform, status: ApplicationStatus | None) -> uuid.UUID:
    """"None of my applications: this email is a new one." Creates the application with what the user typed (pre-filled
    from the email), links the email to it, and applies the status the email implies (an interview invitation for a job
    the user never tracked starts at Interview)."""
    e = _load_waiting(db, user_id, email_id)
    if e.processing_status != EmailMessage.NEEDS_REVIEW:
        raise ApiError.conflict("EMAIL_ALREADY_HANDLED", "This email has already been handled")
    d = e.sender_domain
    site = d if d and not senders.is_job_board(d) and not senders.is_third_party(d) and platform == Platform.CAREER_PAGE else None
    who = e.sender_name if e.sender_name and e.sender_name.strip() else e.sender
    app = create_from_email(db, user_id, company_name, job_title, platform, site, e.received_at or utcnow(), who)

    for m in db.scalars(select(ApplicationEmailMapping).where(ApplicationEmailMapping.email_message_id == e.id)).all():
        m.confirmation_status = ApplicationEmailMapping.REJECTED
    db.add(ApplicationEmailMapping(application_id=app.id, email_message_id=e.id, confirmation_status=ApplicationEmailMapping.CONFIRMED))
    e.processing_status = EmailMessage.MATCHED
    e.reviewed_at = utcnow()
    db.flush()

    target = status if status is not None else e.suggested_status
    if target is not None and target != ApplicationStatus.APPLIED:
        link(db, app, e, target, e.classification_confidence, True)
    return app.id


def dismiss(db: Session, user_id: uuid.UUID, email_id: uuid.UUID) -> None:
    """"This email is not about any of my applications." """
    e = _load_waiting(db, user_id, email_id)
    if e.processing_status != EmailMessage.NEEDS_REVIEW:
        return
    for m in db.scalars(select(ApplicationEmailMapping).where(ApplicationEmailMapping.email_message_id == e.id)).all():
        m.confirmation_status = ApplicationEmailMapping.REJECTED
    e.processing_status = EmailMessage.IGNORED
    e.reviewed_at = utcnow()


_VALID_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def gmail_link(mailbox: str | None, thread_id: str | None, message_id: str | None) -> str | None:
    """A link that opens this email's conversation in the user's Gmail (in the connected mailbox, wherever the mail is
    filed). Gmail's web addresses use the THREAD id: a message id only works when the email starts its conversation, so
    the message id is only a fallback. Gmail ids are plain hex, so anything else is not linked rather than put into a URL."""
    def valid(i: str | None) -> bool:
        return i is not None and _VALID_ID.fullmatch(i) is not None

    ident = thread_id if valid(thread_id) else message_id if valid(message_id) else None
    if ident is None:
        return None
    account = "0" if not mailbox or not mailbox.strip() else quote(mailbox, safe="").replace("%40", "@")
    return f"https://mail.google.com/mail/u/{account}/#all/{ident}"
