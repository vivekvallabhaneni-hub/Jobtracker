"""Scheduled jobs for hosts without a long-running process (Vercel Cron calls these on a schedule).

Vercel sends "Authorization: Bearer <CRON_SECRET>". Without CRON_SECRET set the endpoints are switched off (404),
so they can never be called anonymously.
"""
from __future__ import annotations

import hmac
import os

from fastapi import APIRouter, Header

from app.errors import ApiError

router = APIRouter(prefix="/api/v1/cron")


def _authorize(authorization: str | None) -> None:
    secret = os.environ.get("CRON_SECRET", "").strip()
    if not secret:
        raise ApiError(404, "NOT_FOUND", "Not Found")
    if not authorization or not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        raise ApiError(401, "UNAUTHORIZED", "Missing or invalid cron secret")


@router.get("/gmail-sync")
def gmail_sync(authorization: str | None = Header(default=None)):
    """Reads new hiring mail for every connected user (what the in-process scheduler does elsewhere)."""
    _authorize(authorization)
    from app.gmail.sync import sync_all
    sync_all()
    return {"status": "done"}
