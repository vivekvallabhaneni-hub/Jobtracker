"""Turns one fetched email into: ignored, a new application, a timeline entry / status change on an application, or a
"please check this" item on the Emails page."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import utcnow
from app.enums import ApplicationStatus, EventSource, EventType
from app.gmail import classifier, confirmation_parser, matcher, senders
from app.gmail.applications import create_from_email
from app.gmail.classifier import Kind
from app.gmail.client import GmailMessage
from app.gmail.matcher import Candidate, Decision, Outcome
from app.models import Application, ApplicationEmailMapping, ApplicationEvent, EmailMessage


class Result(str, Enum):
    CREATED = "CREATED"
    UPDATED = "UPDATED"
    LOGGED = "LOGGED"
    REVIEW = "REVIEW"
    IGNORED = "IGNORED"


# Emails below these scores are only suggested to the user, never applied on their own.
AUTO_APPLY = 0.8
AUTO_APPLY_REJECTION = 0.88
SAME_ROLE = 0.5


def cut(s: str | None, max_len: int) -> str | None:
    if s is None:
        return None
    t = s.strip()
    return t if len(t) <= max_len else t[:max_len - 1] + "…"


def _dec(v: float) -> Decimal:
    return Decimal(str(round(v, 3)))


def process(db: Session, user_id: uuid.UUID, account_id: uuid.UUID, account_email: str | None, msg: GmailMessage) -> Result:
    sender = senders.parse(msg.sender)
    if account_email and sender.address.lower() == account_email.lower():
        return _ignored(db, user_id, account_id, msg)
    from_board = senders.is_job_board(sender.domain)

    cls = classifier.classify(msg.subject, msg.body_text)
    if cls.kind == Kind.NONE:
        return _ignored(db, user_id, account_id, msg)
    # From a job board only "your application was sent" counts; the rest (alerts, "profile viewed") is noise.
    if from_board and cls.kind != Kind.CONFIRMATION:
        return _ignored(db, user_id, account_id, msg)

    apps = db.scalars(select(Application).where(Application.user_id == user_id, Application.archived_at.is_(None))
                      .order_by(Application.application_date.desc())).all()
    candidates = [Candidate(a.id, a.company.name, a.job_title, a.external_job_id, a.application_date, a.needs_company, a.needs_title) for a in apps]
    decision = matcher.decide(matcher.Email(sender, msg.subject, msg.body_text, msg.received_at), candidates)

    if cls.kind == Kind.CONFIRMATION:
        # "Your application was received": without the extension this is how an application first gets tracked.
        parsed = confirmation_parser.parse(sender, msg.subject, msg.body_text)
        if parsed is not None and cls.confidence >= AUTO_APPLY and is_new_application(parsed, decision, candidates):
            return _created(db, user_id, account_id, msg, sender, cls, parsed)
        if decision.outcome == Outcome.NONE or (from_board and decision.outcome != Outcome.AUTO):
            # Looks like a new application, but the company (or the email itself) is not clear enough to create it
            # alone: the user sees it on the Emails page and can create it there.
            e = _new_email(user_id, account_id, msg, sender, cls)
            e.processing_status = EmailMessage.NEEDS_REVIEW
            e.reason = cls.reason + ". Looks like a new application, but " + (
                "not certain enough to add it on its own." if parsed is not None else "the company couldn't be read from the email.")
            db.add(e)
            db.flush()
            return Result.REVIEW

    e = _new_email(user_id, account_id, msg, sender, cls)
    needed = AUTO_APPLY_REJECTION if cls.kind == Kind.REJECTED else AUTO_APPLY
    best = decision.best
    if decision.outcome == Outcome.AUTO and cls.confidence >= needed:
        app = db.scalar(select(Application).where(Application.id == best.application_id, Application.user_id == user_id))
        e.processing_status = EmailMessage.MATCHED
        e.reason = f"{cls.reason}. Matched: {best.why}"
        db.add(e)
        db.flush()
        _save_mapping(db, app.id, e.id, best.total, ApplicationEmailMapping.AUTO)
        return Result.UPDATED if link(db, app, e, cls.status, e.classification_confidence, False) else Result.LOGGED

    e.processing_status = EmailMessage.NEEDS_REVIEW
    e.reason = cls.reason + (". No application of yours matches this company." if decision.outcome == Outcome.NONE
                             else ". Could be more than one application, or not certain which." if decision.outcome == Outcome.REVIEW
                             else ". Not sure enough to change the status on its own.")
    db.add(e)
    db.flush()
    for s in decision.ranked:
        _save_mapping(db, s.application_id, e.id, s.total, ApplicationEmailMapping.PENDING_USER)
    return Result.REVIEW


def link(db: Session, app: Application, email: EmailMessage, target: ApplicationStatus | None, confidence: Decimal | None, force: bool) -> bool:
    """Records the email on the application's timeline and, when it moves things forward, updates the status.

    Automatic updates never go backwards, never override an offer/rejection or a withdrawal, and ignore emails older than
    a change the user already made. force=True (the user picked it) skips those checks. Returns True when the status changed.
    """
    current = app.current_status
    when = email.received_at or utcnow()
    change = target is not None and target != current and (force or _may_change(db, app.id, current, target, when))

    who = email.sender_name if email.sender_name and email.sender_name.strip() else email.sender
    text = f'Email from {who}: "{cut(email.subject, 120)}"'
    if change:
        ev = ApplicationEvent.of(app.id, EventType.STATUS_CHANGED, EventSource.EMAIL, text)
        ev.from_status = current
        ev.to_status = target
        app.current_status = target
    else:
        kept = f" (status kept as {current.value})" if target is not None and target != current and target != ApplicationStatus.APPLIED else ""
        ev = ApplicationEvent.of(app.id, EventType.EMAIL_RECEIVED, EventSource.EMAIL, text + kept)
    ev.event_date = when
    ev.confidence_score = confidence
    db.add(ev)
    app.updated_at = utcnow()
    db.flush()
    return change


def _may_change(db: Session, application_id: uuid.UUID, current: ApplicationStatus, target: ApplicationStatus, when: datetime) -> bool:
    if not progresses(current, target):
        return False
    # someone (the user, or a later email) already changed the status after this email was sent; creating the record doesn't count
    later = db.scalar(select(ApplicationEvent.id).where(ApplicationEvent.application_id == application_id,
                                                        ApplicationEvent.event_type == EventType.STATUS_CHANGED,
                                                        ApplicationEvent.event_date > when).limit(1))
    return later is None


def progresses(current: ApplicationStatus, target: ApplicationStatus) -> bool:
    if current == ApplicationStatus.WITHDRAWN:
        return False
    if target == ApplicationStatus.APPLIED:
        return current == ApplicationStatus.SAVED
    if current in (ApplicationStatus.REJECTED, ApplicationStatus.OFFER):
        return False
    if target in (ApplicationStatus.REJECTED, ApplicationStatus.OFFER):
        return True
    return _rank(target) > _rank(current)


def _rank(s: ApplicationStatus) -> int:
    return {ApplicationStatus.SAVED: 0, ApplicationStatus.APPLIED: 1, ApplicationStatus.NO_RESPONSE: 1, ApplicationStatus.SHORTLISTED: 2,
            ApplicationStatus.ASSESSMENT: 3, ApplicationStatus.INTERVIEW: 4}.get(s, 5)


def is_new_application(parsed: confirmation_parser.Parsed, decision: Decision, candidates: list[Candidate]) -> bool:
    """A confirmation is a new application when nothing of the user's is about this company, or when every application
    at that company is for a different role (two applications at one company). The role read from the email is compared
    with each application's title, not with the whole email: LinkedIn lists "Top jobs for you" under the confirmation.
    An application whose role is still unknown counts as the same one."""
    if decision.outcome == Outcome.NONE:
        return True
    if parsed.title is None:
        return False
    parsed_norm = matcher.norm(parsed.title)
    by_id = {c.id: c for c in candidates}
    for s in decision.ranked:
        if s.id_hit:
            return False
        if s.company < matcher.COMPANY_GATE:
            continue
        c = by_id.get(s.application_id)
        if c is None or c.needs_title:
            return False
        same = max(matcher.role_score(c.job_title, parsed_norm), matcher.role_score(parsed.title, matcher.norm(c.job_title)))
        if same >= SAME_ROLE:
            return False
    return True


def _created(db: Session, user_id, account_id, msg: GmailMessage, sender: senders.Sender, cls: classifier.Result,
             parsed: confirmation_parser.Parsed) -> Result:
    when = msg.received_at or utcnow()
    who = sender.name if sender.name and sender.name.strip() else sender.address
    app = create_from_email(db, user_id, parsed.company, parsed.title, parsed.platform, parsed.source_site, when, who)
    e = _new_email(user_id, account_id, msg, sender, cls)
    e.processing_status = EmailMessage.MATCHED
    e.reason = f"{cls.reason}. New application: {parsed.company}" + (f" · {parsed.title}" if parsed.title else "")
    db.add(e)
    db.flush()
    _save_mapping(db, app.id, e.id, cls.confidence, ApplicationEmailMapping.AUTO)
    return Result.CREATED


def _new_email(user_id, account_id, msg: GmailMessage, sender: senders.Sender, cls: classifier.Result) -> EmailMessage:
    return EmailMessage(user_id=user_id, connected_account_id=account_id, provider_message_id=msg.id, provider_thread_id=msg.thread_id,
                        sender=sender.address, sender_name=cut(sender.name, 255), sender_domain=sender.domain,
                        subject=cut(msg.subject, 300), snippet=cut(msg.snippet, 200), received_at=msg.received_at,
                        classification=cls.kind.value, classification_confidence=_dec(cls.confidence), suggested_status=cls.status)


def _save_mapping(db: Session, application_id, email_id, score: float, state: str) -> None:
    db.add(ApplicationEmailMapping(application_id=application_id, email_message_id=email_id,
                                   matching_confidence=_dec(score), confirmation_status=state))
    db.flush()


def _ignored(db: Session, user_id, account_id, msg: GmailMessage) -> Result:
    # nothing else is kept for mail that is not about a job
    db.add(EmailMessage(user_id=user_id, connected_account_id=account_id, provider_message_id=msg.id,
                        processing_status=EmailMessage.IGNORED))
    db.flush()
    return Result.IGNORED
