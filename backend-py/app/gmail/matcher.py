"""Works out which of the user's applications an email is about.

The company is the anchor, and it is read mainly from the sender's own domain (careers@happiestminds.com ->
Happiest Minds), then from the display name, subject and text. The role then tells apart several applications at the
same company. A job ID in the email settles it outright.
"""
from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from app.companies import normalize as normalize_company, strip_accents
from app.gmail import senders
from app.gmail.senders import Sender


@dataclass(frozen=True)
class Candidate:
    id: uuid.UUID
    company_name: str | None
    job_title: str | None
    external_job_id: str | None
    applied_at: datetime | None
    needs_company: bool
    needs_title: bool


@dataclass(frozen=True)
class Email:
    sender: Sender
    subject: str | None
    body: str | None
    received_at: datetime | None


@dataclass(frozen=True)
class Scored:
    application_id: uuid.UUID
    total: float
    company: float
    role: float
    id_hit: bool
    why: str


class Outcome(str, Enum):
    AUTO = "AUTO"
    REVIEW = "REVIEW"
    NONE = "NONE"


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    ranked: list[Scored] = field(default_factory=list)

    @property
    def best(self) -> Scored | None:
        return self.ranked[0] if self.ranked else None


_STOP = {"and", "the", "for", "of", "at", "in", "a", "an", "to", "with", "sr", "jr"}
_TITLE_SPLIT = re.compile(r"\s*[|–—]\s*|\s+-\s+|\(")

# Below this a company is not considered a possible match at all.
COMPANY_GATE = 0.6


def decide(email: Email, candidates: list[Candidate]) -> Decision:
    subject_norm = norm(email.subject)
    body_norm = norm(email.body)
    name_norm = norm(email.sender.name)
    raw_text = ((email.subject or "") + " " + (email.body or "")).lower()
    scored: list[Scored] = []
    for c in candidates:
        id_hit = c.external_job_id is not None and len(c.external_job_id) >= 6 and c.external_job_id.lower() in raw_text
        company = 0.0 if c.needs_company else company_score(c.company_name, email.sender, name_norm, subject_norm, body_norm)
        if company < COMPANY_GATE and not id_hit:
            continue
        role = 0.0 if c.needs_title else role_score(c.job_title, subject_norm + " " + body_norm)
        time = time_score(c.applied_at, email.received_at)
        total = 0.55 * company + 0.35 * role + 0.10 * time
        if time == 0:
            total *= 0.4  # an email that predates the application is probably about something else
        if id_hit:
            total = max(total, 0.97)
        scored.append(Scored(c.id, _round(total), _round(company), _round(role), id_hit, _explain(company, role, id_hit, email)))
    scored.sort(key=lambda s: s.total, reverse=True)  # stable, like Java's List.sort
    if not scored:
        return Decision(Outcome.NONE, [])
    best = scored[0]
    second = scored[1].total if len(scored) > 1 else 0
    clear = best.total - second >= 0.15
    auto = (best.id_hit
            or (best.total >= 0.75 and clear)
            # one application at that company and the email comes from the company's own domain: the role is often not even mentioned
            or (len(scored) == 1 and best.company >= 0.85 and best.total >= 0.55))
    return Decision(Outcome.AUTO if auto else Outcome.REVIEW, scored[:3])


# ---------------------------------------------------------------------------------------------------------- company

def company_score(company_name: str | None, sender: Sender, name_norm: str, subject_norm: str, body_norm: str) -> float:
    n = normalize_company(company_name or "")
    if not n.strip():
        return 0.0
    compact = n.replace(" ", "")
    best = 0.0
    # 1) the sender's own domain (the main signal)
    if not senders.is_third_party(sender.domain):
        label = senders.company_label(sender.domain)
        if label:
            first_word = n.split(" ")[0]
            if label == compact:
                best = 1.0
            elif len(label) >= 4 and compact.startswith(label) and only_generic(compact[len(label):]):
                best = 0.9
            elif len(compact) >= 4 and label.startswith(compact) and only_generic(label[len(compact):]):
                best = 0.9
            elif len(label) >= 3 and label == initials(company_name or ""):
                best = 0.85
            elif len(first_word) >= 5 and label == first_word:
                best = 0.85
    # 2) the company's name written out: sender's display name, then subject, then the text
    short_name = " " not in n and len(n) <= 3
    if has(name_norm, n):
        best = max(best, 0.7 if short_name else 0.9)
    if has(subject_norm, n):
        best = max(best, 0.6 if short_name else 0.85)
    if has(body_norm, n):
        best = max(best, 0.5 if short_name else 0.7)
    return best


# Words that may follow or precede a company's name in its domain or legal name ("happiestminds" + "technologies").
_GENERIC = {"technologies", "technology", "tech", "systems", "solutions", "services", "consulting", "consultancy", "software",
            "softwares", "labs", "global", "india", "limited", "ltd", "group", "corp", "corporation", "inc", "careers", "career",
            "jobs", "hr", "mail", "talent", "hiring", "recruitment", "recruit", "bpm", "digital", "infotech", "engineering",
            "networks", "international", "ventures", "holdings"}


def only_generic(rest: str) -> bool:
    """True when rest is made only of generic words (or is empty); tries every split, so "technologies" is not eaten
    as "tech" + junk."""
    if not rest:
        return True
    return any(rest.startswith(g) and only_generic(rest[len(g):]) for g in _GENERIC)


def initials(company_name: str) -> str:
    """'Tata Consultancy Services' -> 'tcs' (legal suffixes such as Ltd are ignored)."""
    return "".join(w[0] for w in normalize_company(company_name).split(" ") if w)


# ------------------------------------------------------------------------------------------------------------- role

def role_score(job_title: str | None, text_norm: str) -> float:
    if not job_title or not job_title.strip():
        return 0.0
    first = _TITLE_SPLIT.split(job_title.strip())[0].strip()
    phrase = norm(first)
    if not phrase:
        return 0.0
    if has(text_norm, phrase):
        return 1.0
    tokens = [t for t in phrase.split(" ") if len(t) >= 2 and t not in _STOP]
    if not tokens:
        return 0.0
    fraction = sum(1 for t in tokens if has(text_norm, t)) / len(tokens)
    return min(0.6, fraction) if len(tokens) == 1 else fraction


# ------------------------------------------------------------------------------------------------------------- time

def time_score(applied_at: datetime | None, received_at: datetime | None) -> float:
    if applied_at is None or received_at is None:
        return 0.5
    if received_at < applied_at - timedelta(days=1):
        return 0.0
    days = int((received_at - applied_at).total_seconds() // 86400) if received_at >= applied_at else 0
    if days <= 60:
        return 1.0
    if days <= 120:
        return 0.6
    return 0.3


# ---------------------------------------------------------------------------------------------------------- helpers

def norm(s: str | None) -> str:
    if s is None:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", strip_accents(s).lower()).strip()


def has(norm_text: str, norm_phrase: str) -> bool:
    """Whole-word phrase search in already normalised text."""
    if not norm_text or not norm_phrase:
        return False
    return f" {norm_phrase} " in f" {norm_text} "


def _round(v: float) -> float:
    return math.floor(v * 1000.0 + 0.5) / 1000.0  # Java Math.round (half up)


def _explain(company: float, role: float, id_hit: bool, email: Email) -> str:
    parts = []
    if id_hit:
        parts.append("the job ID is in the email")
    if company >= 0.85:
        parts.append("company named in the email" if senders.is_third_party(email.sender.domain)
                     else f"sender domain {email.sender.domain} matches the company")
    elif company >= COMPANY_GATE:
        parts.append("company named in the email")
    if role >= 0.99:
        parts.append("role mentioned")
    elif role >= 0.5:
        parts.append("role partly mentioned")
    return ", ".join(parts)
