"""Companies are shared across users: "Zoho Corporation Pvt. Ltd." and "Zoho" are the same row."""
from __future__ import annotations

import re
import unicodedata

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Company

# Legal suffixes that don't distinguish companies.
SUFFIXES = {"pvt", "private", "ltd", "limited", "llp", "llc", "inc", "incorporated", "corp", "corporation",
            "co", "company", "plc", "gmbh", "sa", "ag", "bv"}
_NON_ALNUM = re.compile(r"[^a-z0-9]+")

# Job boards and applicant-tracking systems host many companies, so their hostname says nothing about the employer.
_SHARED_HOSTS = re.compile(
    r"(^|\.)(linkedin\.com|naukri\.com|indeed\.[a-z.]+|wellfound\.com|angel\.co|instahyre\.com|cutshort\.io|glassdoor\.[a-z.]+|"
    r"internshala\.com|foundit\.[a-z.]+|monsterindia\.com|unstop\.com|hirist\.(tech|com)|iimjobs\.com|apna\.co|"
    r"greenhouse\.io|lever\.co|myworkdayjobs\.com|workday\.com|ashbyhq\.com|smartrecruiters\.com|icims\.com|taleo\.net|"
    r"successfactors\.(com|eu)|jobvite\.com|zohorecruit\.(com|in)|keka\.com|darwinbox\.(in|com)|freshteam\.com|"
    r"recruitee\.com|breezy\.hr|workable\.com|teamtailor\.com|personio\.(de|com)|bamboohr\.com|oraclecloud\.com|"
    r"eightfold\.ai|phenompeople\.com|ripplehire\.com|superset\.com)$")
_GENERIC_LABELS = {"careers", "career", "jobs", "job", "apply", "work", "hiring", "talent", "join", "recruit", "recruitment",
                   "recruiting", "people", "en", "in", "global", "www"}
_SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu"}


def strip_accents(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def normalize(name: str) -> str:
    words = _NON_ALNUM.sub(" ", strip_accents(name).lower()).strip().split(" ")
    end = len(words)
    while end > 1 and words[end - 1] in SUFFIXES:  # keep at least one word
        end -= 1
    return " ".join(words[:end]).strip()


def find_or_create(db: Session, raw_name: str | None) -> Company:
    name = re.sub(r"\s+", " ", (raw_name or "").strip())
    normalized = normalize(name)
    if not normalized:
        raise ApiError.bad_request("INVALID_COMPANY", "Company name is required")
    found = db.scalar(select(Company).where(Company.normalized_name == normalized))
    if found is not None:
        return found
    # Race-safe insert: concurrent captures of the same company never fail on the unique index.
    db.execute(text("INSERT INTO companies (name, normalized_name) VALUES (:name, :normalized) ON CONFLICT (normalized_name) DO NOTHING"),
               {"name": name, "normalized": normalized})
    return db.scalars(select(Company).where(Company.normalized_name == normalized)).one()


def guess_from_host(host: str | None) -> str | None:
    """'careers.acme.co.in' -> 'Acme'. Only for a company's own website: None for job boards / ATS hosts."""
    if not host or not host.strip():
        return None
    h = re.sub(r"^www\.", "", host.lower())
    if _SHARED_HOSTS.search(h):
        return None
    labels = h.split(".")
    if len(labels) < 2:
        return None
    labels.pop()  # TLD
    if labels and labels[-1] in _SECOND_LEVEL and len(labels) > 1:
        labels.pop()
    kept = [label for label in labels if label not in _GENERIC_LABELS]
    name = kept[-1] if kept else None
    if not name or len(name) < 2:
        return None
    return name[0].upper() + name[1:]
