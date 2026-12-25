"""Reads the "From" header and decides how much the sender's domain says about the employer.

Real replies normally come from the company's own domain (careers@happiestminds.com), so that domain is the strongest
sign of which company an email is about. Job boards (their alerts are noise) and hiring platforms (Greenhouse, Lever,
Workday, ...) or free mail (Gmail, Outlook, ...) say nothing about the employer, so for those the company has to come
from the sender's display name, the subject or the text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Sender:
    name: str
    address: str
    domain: str


_NAMED = re.compile(r'^\s*"?([^"<]*?)"?\s*<([^>]+)>\s*$')

# Job boards: what they send is job alerts and "someone viewed your profile". Not an answer from an employer.
_JOB_BOARDS = re.compile(
    r"(^|\.)(linkedin\.com|naukri\.com|naukrigulf\.com|indeed\.[a-z.]+|wellfound\.com|angel\.co|instahyre\.com|cutshort\.io|"
    r"glassdoor\.[a-z.]+|internshala\.com|foundit\.[a-z.]+|monsterindia\.com|monster\.com|unstop\.com|hirist\.(tech|com)|"
    r"iimjobs\.com|apna\.co|ziprecruiter\.com|shine\.com|timesjobs\.com|jobsforher\.com|dice\.com|simplyhired\.com|jooble\.org)$")

# Hiring platforms, assessment vendors and free mail providers: they send for many employers.
_THIRD_PARTY = re.compile(
    r"(^|\.)(greenhouse\.io|greenhouse-mail\.io|lever\.co|hire\.lever\.co|myworkday\.com|myworkdayjobs\.com|workday\.com|ashbyhq\.com|"
    r"smartrecruiters\.com|icims\.com|taleo\.net|successfactors\.(com|eu)|jobvite\.com|zohorecruit\.(com|in)|keka\.com|"
    r"darwinbox\.(in|com)|freshteam\.com|recruitee\.com|breezy\.hr|workable\.com|teamtailor\.com|personio\.(de|com)|bamboohr\.com|"
    r"oraclecloud\.com|eightfold\.ai|phenompeople\.com|ripplehire\.com|superset\.com|hirevue\.com|"
    r"hackerrank\.com|hackerearth\.com|codility\.com|codesignal\.com|mettl\.com|cocubes\.com|testgorilla\.com|codingame\.com|"
    r"devskiller\.com|techgig\.com|amcat\.in|"
    r"gmail\.com|googlemail\.com|yahoo\.[a-z.]+|outlook\.com|hotmail\.com|live\.com|rediffmail\.com|icloud\.com|proton\.me|protonmail\.com)$")

_SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu"}


def parse(from_header: str | None) -> Sender:
    if from_header is None:
        return Sender("", "", "")
    name = ""
    address = from_header.strip()
    m = _NAMED.match(from_header)
    if m:
        name = m.group(1).strip()
        address = m.group(2).strip()
    elif "<" in address and ">" in address:
        address = address[address.index("<") + 1:address.index(">")].strip()
    address = address.lower()
    at = address.rfind("@")
    domain = address[at + 1:] if at >= 0 else ""
    return Sender(name, address, domain)


def is_job_board(domain: str | None) -> bool:
    return bool(domain) and _JOB_BOARDS.search(domain) is not None


def is_third_party(domain: str | None) -> bool:
    """True when the domain does not identify one employer (hiring platforms, assessment vendors, free mail)."""
    return not domain or not domain.strip() or _THIRD_PARTY.search(domain) is not None


def company_label(domain: str | None) -> str:
    """'careers.happiestminds.co.in' -> 'happiestminds' (letters and digits only), or '' when none can be derived."""
    if not domain or not domain.strip():
        return ""
    labels = domain.lower().split(".")
    if len(labels) < 2:
        return ""
    labels.pop()  # top-level domain
    if len(labels) > 1 and labels[-1] in _SECOND_LEVEL:
        labels.pop()
    return re.sub(r"[^a-z0-9]", "", labels[-1])
