"""Fills in the company / role of applications that were saved from a job link only, by reading the link
(port of EnrichmentService.java). Sites that need a login (LinkedIn, for example) can't be read by a server; those
stay flagged "needs details" for the user (or, later, a matching Gmail message) to complete.
"""
from __future__ import annotations

import logging
import re
import uuid
from enum import Enum

from sqlalchemy import select

from app import companies
from app.db import session_scope, utcnow
from app.enrichment import extractor
from app.enrichment.fetcher import FetchedPage, PageFetcher, SafePageFetcher, UnsafeUrlError
from app.enums import EventSource, EventType
from app.models import Application, ApplicationEvent

log = logging.getLogger("app.enrichment")


class Outcome(str, Enum):
    UPDATED = "UPDATED"
    NOTHING_FOUND = "NOTHING_FOUND"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    BLOCKED = "BLOCKED"
    FETCH_FAILED = "FETCH_FAILED"
    NOT_NEEDED = "NOT_NEEDED"
    TOO_MANY_ATTEMPTS = "TOO_MANY_ATTEMPTS"


MAX_ATTEMPTS = 5
LOGIN_URL = re.compile(r"(?i)/(login|signin|sign-in|authwall|uas/login|checkpoint|auth)(/|\?|$)")

_fetcher: PageFetcher | None = None


def get_fetcher() -> PageFetcher:
    global _fetcher
    if _fetcher is None:
        _fetcher = SafePageFetcher()
    return _fetcher


def set_fetcher(fetcher: PageFetcher | None) -> None:
    """Tests: serve canned pages instead of touching the network (None restores the real fetcher)."""
    global _fetcher
    _fetcher = fetcher


def _for_update(db, application_id: uuid.UUID) -> Application | None:
    """Row lock while enrichment writes, so two concurrent runs can't both apply (and double-log) the same result."""
    return db.scalar(select(Application).where(Application.id == application_id)
                     .with_for_update(of=Application).execution_options(populate_existing=True))


def enrich(application_id: uuid.UUID) -> Outcome:
    """Safe to call repeatedly and concurrently. The network fetch happens outside any database transaction.
    Always uses fresh transactions of its own (never the caller's)."""
    with session_scope() as db:
        a = _for_update(db, application_id)
        if a is None or not a.needs_details or a.job_url is None:
            return Outcome.NOT_NEEDED
        if a.enrichment_attempts >= MAX_ATTEMPTS:
            return Outcome.TOO_MANY_ATTEMPTS
        a.enrichment_attempts = a.enrichment_attempts + 1
        a.enrichment_attempted_at = utcnow()
        url = a.job_url

    try:
        page: FetchedPage = get_fetcher().fetch(url)
    except UnsafeUrlError as e:
        log.info("Enrichment skipped for %s: %s", application_id, e)
        return Outcome.BLOCKED
    except Exception as e:  # noqa: BLE001 - any network / parse problem is just "couldn't read it"
        log.info("Enrichment fetch failed for %s: %r", application_id, e)
        return Outcome.FETCH_FAILED

    if page.status in (401, 403, 999, 429) or (page.final_url is not None and LOGIN_URL.search(page.final_url)):
        return Outcome.LOGIN_REQUIRED
    if page.status >= 400 or page.document is None:
        return Outcome.FETCH_FAILED

    found = extractor.extract(page.document, page.final_url)
    if found.is_empty():
        return Outcome.NOTHING_FOUND
    if _looks_like_login_page(extractor.doc_title(page.document), found):
        return Outcome.LOGIN_REQUIRED

    with session_scope() as db:
        result = _apply(db, application_id, found)
    return Outcome.NOTHING_FOUND if result is None else result


def _apply(db, application_id: uuid.UUID, found: extractor.Extracted) -> Outcome:
    a = _for_update(db, application_id)
    if a is None:
        return Outcome.NOT_NEEDED
    filled: list[str] = []

    if a.needs_company and found.company is not None:
        a.company = companies.find_or_create(db, found.company)
        a.needs_company = False
        filled.append(f"company “{found.company}”")
    if a.needs_title and found.title is not None:
        a.job_title = found.title
        a.needs_title = False
        filled.append(f"role “{found.title}”")
    if a.location is None and found.location is not None:
        a.location = found.location
    if a.job_type is None and found.job_type is not None:
        a.job_type = found.job_type
    if a.job_description is None and found.description is not None:
        a.job_description = found.description

    if not filled:
        return Outcome.NOTHING_FOUND
    db.add(ApplicationEvent.of(a.id, EventType.DETAILS_UPDATED, EventSource.SYSTEM,
                               "Read from the job link: " + " and ".join(filled)))
    return Outcome.UPDATED


def _looks_like_login_page(page_title: str | None, found: extractor.Extracted) -> bool:
    """Some login walls return 200 with a generic title; don't trust a "role" taken from one."""
    t = (page_title or "").lower()
    login_title = t.startswith("sign in") or t.startswith("log in") or t.startswith("login") or "authwall" in t
    return login_title and found.description is None
