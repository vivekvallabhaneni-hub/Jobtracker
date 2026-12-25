"""/api/v1/gmail: connect Gmail (read-only), check the inbox, and settle the emails the app was not sure about."""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from fastapi import APIRouter, Query, Response
from fastapi.responses import RedirectResponse
from pydantic import Field

from app.config import get_settings
from app.db import DB
from app.enums import ApplicationStatus, Platform
from app.errors import ApiError
from app.gmail import connection, review, sync as sync_service
from app.jsonutil import ApiModel
from app.security.rate_limiter import limiter
from app.security.tokens import CurrentUserId

log = logging.getLogger("app.gmail.router")
router = APIRouter(prefix="/api/v1/gmail")


class ConfirmRequest(ApiModel):
    application_id: uuid.UUID
    status: ApplicationStatus | None = None


class CreateFromEmailRequest(ApiModel):
    company_name: str = Field(min_length=1, max_length=255)
    job_title: str | None = Field(default=None, max_length=255)
    platform: Platform
    status: ApplicationStatus | None = None


@router.get("/status", response_model=connection.Status)
def status(user_id: CurrentUserId, db: DB):
    return connection.status(db, user_id)


@router.post("/connect")
def connect(user_id: CurrentUserId):
    """Returns the Google consent-screen address; the dashboard sends the browser there."""
    limiter.consume(f"gmail-connect:{user_id}", 10, timedelta(hours=1))
    return {"url": connection.authorization_url(user_id)}


@router.get("/callback")
def callback(db: DB, code: str | None = None, state: str | None = None, error: str | None = None):
    """Google sends the browser here after the consent screen (so there is no bearer token; the signed state identifies
    the user). It then bounces back to the dashboard with ?gmail=connected | denied | error."""
    if error is not None or code is None or state is None:
        result = "denied"
    else:
        try:
            with db.begin_nested():
                connection.complete(db, code, state)
            result = "connected"
        except ApiError as e:
            log.warning("Gmail connect failed: %s", e.code)
            result = "error"
        except Exception as e:  # noqa: BLE001
            log.warning("Gmail connect failed: %s", e)
            result = "error"
    frontend = get_settings().frontend_url.rstrip("/")
    return RedirectResponse(f"{frontend}/settings?gmail={result}", status_code=302)


@router.post("/sync", response_model=sync_service.Summary)
def sync(user_id: CurrentUserId):
    limiter.consume(f"gmail-sync:{user_id}", 12, timedelta(hours=1))
    return sync_service.sync(user_id)


@router.delete("", status_code=204)
def disconnect(user_id: CurrentUserId, db: DB):
    connection.disconnect(db, user_id)
    return Response(status_code=204)


@router.get("/emails", response_model=list[review.EmailItem])
def emails(user_id: CurrentUserId, db: DB, state: str = Query("review")):
    """state=review (default): emails waiting for the user. state=all: everything job-related that was read."""
    return review.list_emails(db, user_id, state.lower() != "all")


@router.post("/emails/{email_id}/confirm", status_code=204)
def confirm(email_id: uuid.UUID, req: ConfirmRequest, user_id: CurrentUserId, db: DB):
    review.confirm(db, user_id, email_id, req.application_id, req.status)
    return Response(status_code=204)


@router.post("/emails/{email_id}/create", status_code=201)
def create_from(email_id: uuid.UUID, req: CreateFromEmailRequest, user_id: CurrentUserId, db: DB):
    """Creates a new application from an email waiting for review; returns its id."""
    if not req.company_name.strip():
        raise ApiError(400, "VALIDATION_FAILED", "Some fields are invalid", {"errors": {"companyName": "must not be blank"}})
    return {"applicationId": review.create_from(db, user_id, email_id, req.company_name, req.job_title, req.platform, req.status)}


@router.post("/emails/{email_id}/dismiss", status_code=204)
def dismiss(email_id: uuid.UUID, user_id: CurrentUserId, db: DB):
    review.dismiss(db, user_id, email_id)
    return Response(status_code=204)
