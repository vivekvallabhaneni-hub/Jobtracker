"""Enums stored as their names (VARCHAR) in the database and sent as names in JSON, exactly as in the Java backend."""
from enum import Enum


class _Named(str, Enum):
    def __str__(self) -> str:  # f"{status}" -> "APPLIED"
        return self.value


class ApplicationStatus(_Named):
    SAVED = "SAVED"
    APPLIED = "APPLIED"
    ASSESSMENT = "ASSESSMENT"
    SHORTLISTED = "SHORTLISTED"
    INTERVIEW = "INTERVIEW"
    OFFER = "OFFER"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"
    NO_RESPONSE = "NO_RESPONSE"


class Platform(_Named):
    LINKEDIN = "LINKEDIN"
    NAUKRI = "NAUKRI"
    INDEED = "INDEED"
    WELLFOUND = "WELLFOUND"
    INSTAHYRE = "INSTAHYRE"
    CUTSHORT = "CUTSHORT"
    GLASSDOOR = "GLASSDOOR"
    INTERNSHALA = "INTERNSHALA"
    FOUNDIT = "FOUNDIT"
    UNSTOP = "UNSTOP"
    HIRIST = "HIRIST"
    IIMJOBS = "IIMJOBS"
    APNA = "APNA"
    CAREER_PAGE = "CAREER_PAGE"
    OTHER = "OTHER"


class JobType(_Named):
    FULL_TIME = "FULL_TIME"
    PART_TIME = "PART_TIME"
    INTERNSHIP = "INTERNSHIP"
    CONTRACT = "CONTRACT"


class CaptureSource(_Named):
    EXTENSION_AUTO = "EXTENSION_AUTO"      # extension detected a confirmed submission on the page
    EXTENSION_MANUAL = "EXTENSION_MANUAL"  # user pressed Save in the extension popup
    MANUAL = "MANUAL"                      # added in the dashboard
    EMAIL = "EMAIL"                        # created from a "your application was received" email in Gmail


class EventSource(_Named):
    EXTENSION = "EXTENSION"
    EMAIL = "EMAIL"
    USER = "USER"
    SYSTEM = "SYSTEM"


class EventType(_Named):
    SAVED = "SAVED"
    APPLIED = "APPLIED"
    STATUS_CHANGED = "STATUS_CHANGED"
    NOTE = "NOTE"
    ARCHIVED = "ARCHIVED"
    UNARCHIVED = "UNARCHIVED"
    EMAIL_RECEIVED = "EMAIL_RECEIVED"
    DETAILS_UPDATED = "DETAILS_UPDATED"


class View(_Named):
    ALL = "ALL"
    APPLIED = "APPLIED"
    ASSESSMENT = "ASSESSMENT"
    INTERVIEW = "INTERVIEW"
    OFFER = "OFFER"
    REJECTED = "REJECTED"
    ARCHIVED = "ARCHIVED"


def parse_enum(enum_cls, raw):
    """Query params in any case, '-' or '_': ?view=interview and ?view=INTERVIEW both work. Blank -> None."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    return enum_cls(s.upper().replace("-", "_"))
