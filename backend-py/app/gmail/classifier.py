"""Decides what a hiring email says: rejected, offer, interview, assessment, shortlisted, "we received your
application", or nothing about the user's applications. Rule based: the best-scoring matching rule of each kind counts,
and when several kinds match strongly the more decisive one wins (a rejection mentions the interview that happened).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from app.enums import ApplicationStatus


class Kind(str, Enum):
    REJECTED = "REJECTED"
    OFFER = "OFFER"
    INTERVIEW = "INTERVIEW"
    ASSESSMENT = "ASSESSMENT"
    SHORTLISTED = "SHORTLISTED"
    CONFIRMATION = "CONFIRMATION"
    NONE = "NONE"


@dataclass(frozen=True)
class Result:
    """status is what the email implies for the application (None when the email is not about a hiring decision)."""
    kind: Kind
    status: ApplicationStatus | None
    confidence: float
    reason: str


NONE = Result(Kind.NONE, None, 0, "Not a hiring email")


@dataclass(frozen=True)
class _Rule:
    kind: Kind
    pattern: re.Pattern
    weight: float


def _r(kind: Kind, weight: float, regex: str) -> _Rule:
    return _Rule(kind, re.compile(regex, re.IGNORECASE | re.DOTALL), weight)


# Up to 80 characters that stay inside one sentence (a full stop followed by a space or the end ends it).
_SAME_SENTENCE = r"(?:(?![.!?](?:\s|$)).){0,80}"

_RULES = [
    # ---- rejected
    _r(Kind.REJECTED, 0.93, r"regret to (inform|tell|let you know|advise|share)"),
    _r(Kind.REJECTED, 0.92, r"not (been )?(selected|shortlisted|successful|chosen|considered)"),
    _r(Kind.REJECTED, 0.92, r"(will|would|are|is|can|could|am|do|does) not (be )?(moving|move|proceed|proceeding|progress|progressing|taking|pursue|pursuing|continue|continuing|going)"),
    _r(Kind.REJECTED, 0.92, r"not (be )?(moving|proceeding|going) forward"),
    _r(Kind.REJECTED, 0.92, r"(move|moving|proceed|proceeding|go|going|pursue|pursuing|continue|continuing)( forward| ahead)? with (other|another|different|a different)"),
    _r(Kind.REJECTED, 0.9, r"(decided|chosen|selected|opted).{0,60}other candidates"),
    _r(Kind.REJECTED, 0.9, r"no longer (under consideration|being considered|in consideration)"),
    _r(Kind.REJECTED, 0.88, r"unable to (offer|move|proceed|take|extend|invite|progress|continue)"),
    _r(Kind.REJECTED, 0.85, r"(position|role|vacancy) (has been|was|is now) (filled|closed|cancelled|canceled)"),
    _r(Kind.REJECTED, 0.85, r"application (was|has been|is) (unsuccessful|declined|rejected|not successful)"),
    _r(Kind.REJECTED, 0.8, r"\bunsuccessful\b"),
    _r(Kind.REJECTED, 0.55, r"\bunfortunately\b"),
    # ---- offer
    _r(Kind.OFFER, 0.93, r"(pleased|happy|delighted|excited|thrilled|glad) to (extend|offer|make you|welcome you)"),
    _r(Kind.OFFER, 0.88, r"offer letter|letter of (offer|intent)|offer of employment|employment offer|job offer"),
    _r(Kind.OFFER, 0.85, r"extend (you )?(an|the|our) (formal )?offer"),
    _r(Kind.OFFER, 0.8, r"congratulations.{0,200}(offer|selected|welcome|join)"),
    _r(Kind.OFFER, 0.8, r"(your|the) offer (is|has been|of|for)"),
    # ---- interview
    _r(Kind.INTERVIEW, 0.9, r"invite you (to|for) (an? |the )?(interview|call|chat|discussion|conversation|round)"),
    _r(Kind.INTERVIEW, 0.85, r"interview" + _SAME_SENTENCE + r"(invit|schedul|slot|availab|confirm|link|panel|zoom|google meet|teams|calendar|time)"),
    _r(Kind.INTERVIEW, 0.85, r"(invit|schedul|slot|availab|confirm|zoom|google meet|teams|calendar)" + _SAME_SENTENCE + r"interview"),
    _r(Kind.INTERVIEW, 0.8, r"(technical|hr|managerial|final|first|second|panel|face[- ]to[- ]face|video|telephonic|virtual|onsite|on-site) (round|interview|discussion)"),
    _r(Kind.INTERVIEW, 0.65, r"would like to (schedule|speak|talk|connect|discuss|have a (call|chat))"),
    _r(Kind.INTERVIEW, 0.62, r"\binterview\b"),
    # ---- assessment
    _r(Kind.ASSESSMENT, 0.88, r"(online|coding|technical|aptitude|skills?|written|take[- ]home|pre[- ]?employment|video|logical|programming) (assessment|test|challenge|exam|assignment|screening)"),
    _r(Kind.ASSESSMENT, 0.85, r"assessment link|complete (the|this|your) (test|assessment|challenge)|attempt (the|this|your) (test|assessment)"),
    _r(Kind.ASSESSMENT, 0.8, r"hackerrank|hackerearth|codility|codesignal|mettl|cocubes|testgorilla|hirevue|codingame|devskiller|techgig|amcat"),
    # ---- shortlisted
    _r(Kind.SHORTLISTED, 0.88, r"\bshort-?listed\b"),
    _r(Kind.SHORTLISTED, 0.85, r"(selected|moving|moved|progress\w*|advanc\w*|proceed\w*) (you )?(to|for|into|on to) the next (round|stage|step|phase)"),
    _r(Kind.SHORTLISTED, 0.8, r"your (profile|application|resume|cv|candidature) (has been|is|was) (selected|forwarded|found suitable|considered|shortlisted)"),
    _r(Kind.SHORTLISTED, 0.8, r"would like to (move|proceed) (forward|ahead)(?! with (other|another|different))"),
    _r(Kind.SHORTLISTED, 0.75, r"profile (matches|is a (good )?match|found suitable)"),
    _r(Kind.SHORTLISTED, 0.7, r"next (round|stage)"),
    # ---- received / acknowledged
    _r(Kind.CONFIRMATION, 0.82, r"thank(s| you) for (applying|your application|submitting your application)"),
    _r(Kind.CONFIRMATION, 0.82, r"(application|candidature) (has been |was |is )?(successfully )?(received|submitted|registered)"),
    _r(Kind.CONFIRMATION, 0.82, r"(we have|we've|we) received your (application|resume|cv|profile)"),
    _r(Kind.CONFIRMATION, 0.8, r"successfully applied|applied successfully|application confirmation|you('ve| have) (successfully )?applied"),
    _r(Kind.CONFIRMATION, 0.9, r"(your )?application (was |has been )?(successfully )?sent to"),
    _r(Kind.CONFIRMATION, 0.9, r"indeed application:|application submitted"),
    _r(Kind.CONFIRMATION, 0.75, r"thank(s| you) for your interest in"),
    _r(Kind.CONFIRMATION, 0.82, r"(is|are|currently|now) (currently |now )?(reviewing|going through|evaluating) (all |the |your |every )?(applications?|profiles?|resumes?|cvs?|candidates)"),
    _r(Kind.CONFIRMATION, 0.78, r"(application|profile|candidature) (is|will be) (currently |now )?(under review|being (reviewed|evaluated|considered))"),
    _r(Kind.CONFIRMATION, 0.7, r"(under review|being reviewed|reviewing your (application|profile|resume|cv))"),
]

# Sentences that only describe what MIGHT happen ("If your profile is shortlisted, we will contact you about the
# interview process", "only shortlisted candidates will be contacted"). They are an acknowledgement, not news, so they
# are ignored for everything except rejections.
_HYPOTHETICAL = re.compile(
    r"\b(if|in case|should|once|in the event|provided)\b[^.!?]{0,100}\b(short-?listed|selected|qualif\w+|move[sd]? forward|proceed\w*|progress\w*|match(es)?|suitable|fit)\b"
    r"|\bonly (the )?(short-?listed|selected|qualified|suitable)\b"
    r"|\bcandidates (who are|that are|whose [^.!?]{0,30} (is|are)) (short-?listed|selected)\b"
    r"|\b(will|would) (only )?(be )?(contact|reach out|get in touch|notify|inform)\w*[^.!?]{0,60}\bif\b",
    re.IGNORECASE)

# Bulk mail that mentions jobs but is not an answer about the user's application.
_MARKETING = re.compile(
    r"job alert|jobs for you|recommended jobs|new jobs|jobs matching|similar jobs|jobs you may|top companies|webinar|newsletter|% off|discount|"
    r"special offer|limited[- ]time offer|free trial|sale ends", re.IGNORECASE)

# When several kinds match strongly, the more decisive one wins.
PRIORITY = [Kind.REJECTED, Kind.OFFER, Kind.INTERVIEW, Kind.ASSESSMENT, Kind.SHORTLISTED, Kind.CONFIRMATION]
_STRONG = 0.8
_MIN = 0.6


def _without_hypotheticals(text: str) -> str:
    return " ".join(s for s in re.split(r"(?<=[.!?])\s+", text) if not _HYPOTHETICAL.search(s)).strip()


def _clean(s: str | None) -> str:
    if s is None:
        return ""
    return re.sub(r"\s+", " ", s.replace("’", "'").replace("‘", "'")).strip().lower()


def _abbreviate(s: str, max_len: int) -> str:
    return s if len(s) <= max_len else s[:max_len - 1] + "…"


def classify(subject: str | None, body: str | None) -> Result:
    subj = _clean(subject)
    text = _clean(subj + " . " + (body or ""))
    soft = _without_hypotheticals(text)
    best: dict[Kind, float] = {}
    why: dict[Kind, str] = {}
    for rule in _RULES:
        m = rule.pattern.search(subj)
        from_subject = m is not None
        if not from_subject:
            m = rule.pattern.search(text if rule.kind == Kind.REJECTED else soft)
            if m is None:
                continue
        score = min(0.97, rule.weight + (0.04 if from_subject else 0))
        if score > best.get(rule.kind, 0):
            best[rule.kind] = score
            why[rule.kind] = '"' + _abbreviate(m.group().strip(), 60) + '"'

    chosen = Kind.NONE
    for k in PRIORITY:
        if best.get(k, 0) >= _STRONG:
            chosen = k
            break
    if chosen == Kind.NONE:
        top = 0.0
        for k in PRIORITY:
            if best.get(k, 0) >= _MIN and best[k] > top:
                top = best[k]
                chosen = k
    if chosen == Kind.NONE:
        return NONE
    score = best[chosen]
    if score < 0.9 and _MARKETING.search(text):
        return Result(Kind.NONE, None, 0, "Looks like a job alert or promotion")
    return Result(chosen, status_of(chosen), score, "Email says " + why[chosen])


def status_of(kind: Kind) -> ApplicationStatus | None:
    return {
        Kind.REJECTED: ApplicationStatus.REJECTED,
        Kind.OFFER: ApplicationStatus.OFFER,
        Kind.INTERVIEW: ApplicationStatus.INTERVIEW,
        Kind.ASSESSMENT: ApplicationStatus.ASSESSMENT,
        Kind.SHORTLISTED: ApplicationStatus.SHORTLISTED,
        Kind.CONFIRMATION: ApplicationStatus.APPLIED,
    }.get(kind)
