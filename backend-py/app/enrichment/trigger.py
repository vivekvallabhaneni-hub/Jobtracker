"""Runs enrichment in the background once the saving transaction has committed, so saving stays fast
(port of EnrichmentTrigger.java + the ApplicationNeedsEnrichment event).

ENRICHMENT_ASYNC=false (Java: app.enrichment.async=false) runs it synchronously right after the commit, before the
response is sent; tests use that (or set trigger.ASYNC = False) so a GET straight after the save sees the result.
"""
from __future__ import annotations

import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event
from sqlalchemy.orm import Session

log = logging.getLogger("app.enrichment")

ASYNC: bool = os.environ.get("ENRICHMENT_ASYNC", "true").strip().lower() not in ("false", "0", "no", "off")

_executor: ThreadPoolExecutor | None = None
_PENDING = "enrichment_pending"


def _pool() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="enrich-")
    return _executor


def _job(application_id: uuid.UUID) -> None:
    from app.enrichment import service
    try:
        log.debug("Enrichment for %s: %s", application_id, service.enrich(application_id).value)
    except Exception:  # noqa: BLE001
        log.warning("Enrichment crashed for %s", application_id, exc_info=True)


def run(application_id: uuid.UUID) -> None:
    if ASYNC:
        _pool().submit(_job, application_id)
    else:
        _job(application_id)


def _after_commit(session: Session) -> None:
    pending = session.info.pop(_PENDING, None)
    for application_id in pending or ():
        run(application_id)


def _after_rollback(session: Session) -> None:
    session.info.pop(_PENDING, None)


def after_commit(db: Session, application_id: uuid.UUID) -> None:
    """Enrich this application once db's current transaction commits (nothing happens if it rolls back)."""
    if not db.info.get("enrichment_listeners"):
        event.listen(db, "after_commit", _after_commit)
        event.listen(db, "after_rollback", _after_rollback)
        db.info["enrichment_listeners"] = True
    db.info.setdefault(_PENDING, []).append(application_id)
