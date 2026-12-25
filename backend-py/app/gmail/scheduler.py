"""Background inbox check for every connected user: first run 2 minutes after start, then every GMAIL_SYNC_INTERVAL
(default 15m) after the previous run finished. GMAIL_SCHEDULER_ENABLED=false turns it off."""
from __future__ import annotations

import logging
import threading

from app.config import get_settings

log = logging.getLogger("app.gmail.scheduler")
INITIAL_DELAY_SECONDS = 120

_stop = threading.Event()
_thread: threading.Thread | None = None


def _loop(interval_seconds: float) -> None:
    from app.gmail.sync import sync_all
    if _stop.wait(INITIAL_DELAY_SECONDS):
        return
    while not _stop.is_set():
        try:
            sync_all()
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("Background Gmail sync failed")
        if _stop.wait(interval_seconds):
            return


def start() -> None:
    global _thread
    s = get_settings()
    if not s.gmail_scheduler_enabled or (_thread is not None and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, args=(s.gmail_sync_interval.total_seconds(),), name="gmail-sync", daemon=True)
    _thread.start()
    log.info("Gmail background sync every %s", s.gmail_sync_interval)


def stop() -> None:
    _stop.set()
