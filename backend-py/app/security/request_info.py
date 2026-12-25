"""Client address / browser of the current HTTP request (placeholders outside a request).

A middleware in app.main stores the request in a context variable, so services can read it without passing it around.
"""
from __future__ import annotations

from contextvars import ContextVar

from starlette.requests import Request

from app.config import get_settings

current_request: ContextVar[Request | None] = ContextVar("current_request", default=None)


def ip() -> str:
    r = current_request.get()
    if r is None:
        return "unknown"
    mode = get_settings().forward_headers
    if mode in ("framework", "last"):
        entries = [e.strip() for e in ",".join(r.headers.getlist("X-Forwarded-For")).split(",") if e.strip()]
        if entries:
            return entries[0] if mode == "framework" else entries[-1]
    return r.client.host if r.client else "unknown"


def user_agent() -> str | None:
    r = current_request.get()
    ua = r.headers.get("User-Agent") if r is not None else None
    return ua[:255] if ua else None
