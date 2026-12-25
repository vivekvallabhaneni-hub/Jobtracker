"""Reads "you applied" emails (LinkedIn "Your application was sent to Acme", Indeed "Indeed Application: Java
Developer", Naukri, and company / ATS "Thank you for applying to Acme") and works out the company, the role and where
the application was made, so an application can be created from the email alone, without the extension.

Returns None unless the company is known with reasonable certainty: a wrong company would create a junk application.
The role is optional (the user can fill it in later).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.enums import Platform
from app.gmail import senders
from app.gmail.senders import Sender


@dataclass(frozen=True)
class Parsed:
    """title is None when it could not be read. source_site is the employer's own domain, when the email came from it."""
    company: str
    title: str | None
    platform: Platform
    source_site: str | None


# A name: starts with a letter or digit, then letters, digits, spaces and & . ' ( ) - , / + up to 80 characters (lazy).
_NAME = r"((?:[^\W_])(?:[^\W_]|[&.'’() ,/+-]){0,79}?)"
# What ends a company or role inside a sentence.
_STOP = (r"(?=\s*(?:[!?:;|\n\"“”]|\.(?:\s|$)|,\s|$|\s[-–—]\s|"
         r"\s(?:for|and|has|have|we|is|are|was|on|in|via|through|team|today|recently)\b))")
_ROLE_WORD = r"(?:\s+(?:position|role|job|opening|vacancy|opportunity|post))?"


def _p(regex: str) -> re.Pattern:
    return re.compile(regex, re.IGNORECASE)


# Patterns that name both the role and the company. Group 1 = role, group 2 = company.
_ROLE_AT_COMPANY = [
    _p(r"(?:applying|applied|application|apply|interest)(?:\s+(?:to|for|in))\s+(?:the\s+)?(?:position\s+of\s+|role\s+of\s+)?"
       + _NAME + _ROLE_WORD + r"\s+(?:at|with|@)\s+" + _NAME + _STOP),
    _p(r"(?:position|role|post)\s+of\s+" + _NAME + r"\s+(?:at|with)\s+" + _NAME + _STOP),
]

# Patterns that name only the company. Group 1 = company.
_COMPANY_ONLY = [
    _p(r"application\s+(?:was\s+|has\s+been\s+)?(?:successfully\s+)?sent\s+to\s+" + _NAME + _STOP),
    _p(r"items\s+were\s+sent\s+to\s+" + _NAME + _STOP),
    _p(r"thank(?:s|\s+you)\s+for\s+(?:applying|your\s+application|submitting\s+your\s+application)\s+(?:to|at|with)\s+(?:the\s+)?" + _NAME + _STOP),
    _p(r"thank(?:s|\s+you)\s+for\s+your\s+interest\s+in\s+(?:joining\s+|working\s+(?:at|with)\s+|a\s+career\s+(?:at|with)\s+)?" + _NAME + _STOP),
    _p(r"(?:application|candidature)\s+(?:to|with|at)\s+" + _NAME + r"\s+(?:has\s+been|was|is)\b"),
    _p(r"(?:applying|applied)\s+(?:to|at|with)\s+" + _NAME + _STOP),
]

# Patterns that name only the role. Group 1 = role.
_ROLE_ONLY = [
    _p(r"indeed\s+application:\s*" + _NAME + _STOP),
    _p(r"application\s+(?:sent|submitted|received)\s*(?::|for)\s*(?:the\s+)?" + _NAME + _ROLE_WORD + _STOP),
    _p(r"(?:applying|applied|application|apply)\s+for\s+(?:the\s+)?(?:position\s+of\s+|role\s+of\s+)?" + _NAME + _ROLE_WORD + _STOP),
]

# "Acme Hiring Team", "Acme Recruiting", "Acme Careers", "Acme via Greenhouse" -> "Acme".
_SENDER_SUFFIX = _p(r"\s*(?:[-|,@]\s*)?(?:\bvia\b.*|\b(?:hiring|recruiting|recruitment|talent(?:\s+acquisition)?|careers?|jobs|hr|people|"
                    r"human\s+resources|ta)\b(?:\s+(?:team|department|dept))?|\bteam\b)\s*$")

# Words that are never a company or a role on their own.
_NOT_A_NAME = {
    "us", "our", "our team", "the team", "team", "you", "your", "this", "this role", "this position", "the role", "the position", "the job",
    "position", "role", "job", "jobs", "opportunity", "opening", "company", "the company", "our company", "it", "them", "a job", "a role",
    "noreply", "no-reply", "no reply", "donotreply", "notifications", "linkedin", "indeed", "naukri", "naukri.com", "greenhouse", "lever",
    "workday", "ashby", "smartrecruiters", "icims", "unknown", "applicant", "candidate", "careers", "hiring team", "recruiting team"}


def parse(sender: Sender, subject: str | None, body: str | None) -> Parsed | None:
    subj = _tidy(subject)
    text = _tidy(body)
    platform = platform_of(sender.domain)
    from_board = platform != Platform.CAREER_PAGE
    own_domain = not from_board and not senders.is_third_party(sender.domain)

    company: str | None = None
    title: str | None = None
    for source in (subj, text):
        for pat in _ROLE_AT_COMPANY:
            m = pat.search(source)
            if m and (company is None or title is None):
                c = clean_name(m.group(2))
                t = clean_title(m.group(1))
                if c is not None and company is None:
                    company = c
                if t is not None and title is None and c is not None:
                    title = t
        if company is None:
            for pat in _COMPANY_ONLY:
                m = pat.search(source)
                if m:
                    company = clean_name(m.group(1))
                    if company is not None:
                        break
        if title is None:
            for pat in _ROLE_ONLY:
                m = pat.search(source)
                if m:
                    title = clean_title(m.group(1))
                    if title is not None:
                        break

    # Hiring platforms send in the employer's name ("Acme Hiring Team <no-reply@greenhouse.io>"); a company's own domain
    # names the employer outright. A job board's display name is the board itself, so it never counts.
    if company is None and not from_board:
        company = clean_name(_SENDER_SUFFIX.sub("", sender.name or ""))
    if company is None and own_domain:
        company = _capitalize(senders.company_label(sender.domain))
    if company is None:
        return None

    # LinkedIn and Indeed print the role on the line above "Acme · Bengaluru" / "Acme - Bengaluru".
    if title is None:
        title = _line_above(body, company)
    if title is not None and title.lower() == company.lower():
        title = None
    return Parsed(company, title, platform, sender.domain if own_domain else None)


def platform_of(domain: str | None) -> Platform:
    d = (domain or "").lower()

    def on(pattern: str) -> bool:
        return re.fullmatch(pattern, d) is not None

    if d == "linkedin.com" or d.endswith(".linkedin.com"):
        return Platform.LINKEDIN
    if on(r"(^|.*\.)naukri(gulf)?\.com"):
        return Platform.NAUKRI
    if on(r"(^|.*\.)indeed\.[a-z.]+") or on(r"(^|.*\.)indeedemail\.com"):
        return Platform.INDEED
    for pattern, platform in ((r"(^|.*\.)instahyre\.com", Platform.INSTAHYRE), (r"(^|.*\.)cutshort\.io", Platform.CUTSHORT),
                              (r"(^|.*\.)glassdoor\.[a-z.]+", Platform.GLASSDOOR), (r"(^|.*\.)internshala\.com", Platform.INTERNSHALA),
                              (r"(^|.*\.)foundit\.[a-z.]+", Platform.FOUNDIT), (r"(^|.*\.)unstop\.com", Platform.UNSTOP),
                              (r"(^|.*\.)hirist\.(tech|com)", Platform.HIRIST), (r"(^|.*\.)iimjobs\.com", Platform.IIMJOBS),
                              (r"(^|.*\.)apna\.co", Platform.APNA)):
        if on(pattern):
            return platform
    if senders.is_job_board(d):
        return Platform.OTHER
    return Platform.CAREER_PAGE


def _line_above(body: str | None, company: str) -> str | None:
    if body is None:
        return None
    c = company.lower()
    previous: str | None = None
    for raw in re.split(r"\r?\n", body):
        line = raw.strip()
        if not line:
            continue
        lower = line.lower()
        if previous is not None and lower.startswith(c) and len(lower) > len(c) and re.fullmatch(r"\s*[·•|\-–—,].*", lower[len(c):], re.DOTALL):
            return clean_title(previous)
        previous = line
    return None


def _tidy(s: str | None) -> str:
    if s is None:
        return ""
    return re.sub(r"[ \t]+", " ", s.replace("\u00a0", " ").replace("’", "'")).strip()


def clean_name(raw: str | None) -> str | None:
    if raw is None:
        return None
    s = raw.strip()
    s = re.sub(r"^[\"'“”]+|[\"'“”.,:;!-]+$", "", s)
    s = re.sub(r"(?i)^the\s+", "", s)
    s = re.sub(r"(?i)\s+(?:team|family)$", "", s).strip()
    if len(s) < 2 or len(s) > 80:
        return None
    if s.lower() in _NOT_A_NAME:
        return None
    if not re.search(r"[^\W\d_]", s):  # needs at least one letter
        return None
    return s


def clean_title(raw: str | None) -> str | None:
    s = clean_name(raw)
    if s is None:
        return None
    s = re.sub(r"(?i)^(?:a|an)\s+", "", s)
    s = re.sub(r"(?i)\s+(?:position|role|job|opening|vacancy|opportunity|post)$", "", s).strip()
    if len(s) < 2 or len(s) > 150 or s.lower() in _NOT_A_NAME:
        return None
    return s


def _capitalize(label: str | None) -> str | None:
    if not label or not label.strip() or len(label) < 2:
        return None
    return label[0].upper() + label[1:]
