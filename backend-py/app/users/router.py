"""The signed-in user's profile, password, sessions, security activity, data export and account deletion."""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import service as auth_service
from app.auth.schemas import AuthResponse
from app.db import DB, utcnow
from app.errors import ApiError
from app.mail import auth_emails
from app.mail.mailer import get_mailer
from app.models import User
from app.security import audit as audit_types
from app.security import password_policy
from app.security.audit import audit
from app.security.rate_limiter import limiter
from app.security.tokens import CurrentUserId
from app.users.schemas import ChangePasswordRequest, ExportResponse, SecurityEvent, UpdateProfileRequest, UserDto

log = logging.getLogger(__name__)
audit_log = logging.getLogger("audit")

router = APIRouter(prefix="/api/v1/me")

PWCHANGE_WINDOW = timedelta(minutes=15)


def _load(db: Session, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise ApiError(401, "ACCOUNT_NOT_FOUND", "This account no longer exists")
    return u


def _safe_image_url(raw: str) -> str | None:
    """Only web addresses may be stored as a picture, never javascript:/data: URLs."""
    v = raw.strip()
    if not v:
        return None
    if v[:8].lower() != "https://":
        raise ApiError.bad_request("INVALID_URL", "Profile picture must be an https:// link")
    return v


@router.get("", response_model=UserDto)
def me(user_id: CurrentUserId, db: DB):
    return UserDto.of(_load(db, user_id))


@router.patch("", response_model=UserDto)
def update(req: UpdateProfileRequest, user_id: CurrentUserId, db: DB):
    u = _load(db, user_id)
    if req.name is not None and req.name.strip():
        u.name = req.name.strip()
    if req.profile_image is not None:
        u.profile_image = _safe_image_url(req.profile_image)
    db.flush()
    db.refresh(u)
    return UserDto.of(u)


@router.post("/password", response_model=AuthResponse)
def change_password(req: ChangePasswordRequest, user_id: CurrentUserId, db: DB):
    """Change password (Google-only accounts may set a first one without a current password). All other sessions are
    cancelled; the caller gets a fresh token so they stay signed in, and an email tells the owner it happened."""
    u = _load(db, user_id)
    if u.password_hash is not None:
        key = f"pwchange:{u.id}"
        limiter.assert_below(key, 5, PWCHANGE_WINDOW)  # can't be used to guess the current password
        if req.current_password is None or not auth_service.password_matches(req.current_password, u.password_hash):
            limiter.record(key, PWCHANGE_WINDOW)
            raise ApiError(400, "WRONG_PASSWORD", "Current password is incorrect")
    password_policy.validate(req.new_password, u.email, u.name)
    u.password_hash = auth_service.hash_password(req.new_password)
    u.token_version = u.token_version + 1
    db.flush()
    audit.record(db, u.id, audit_types.PASSWORD_CHANGED)
    try:
        m = auth_emails.password_changed(u.name)
        get_mailer().send(u.email, m.subject, m.body)
    except Exception as e:  # noqa: BLE001
        log.error("Could not send password-changed email: %r", e)
    return auth_service.respond(u)


@router.post("/sessions/revoke", status_code=204)
def revoke_sessions(user_id: CurrentUserId, db: DB):
    """"Log out everywhere": cancels every token, including this one and the extension's."""
    u = _load(db, user_id)
    u.token_version = u.token_version + 1
    audit.record(db, u.id, audit_types.SESSIONS_REVOKED)
    return Response(status_code=204)


@router.get("/security-events", response_model=list[SecurityEvent])
def security_events(user_id: CurrentUserId, db: DB):
    """The account owner's recent security activity ("was that me?")."""
    return [SecurityEvent(id=e.id, type=e.type, ip=e.ip, device=e.device, at=e.at) for e in audit.recent(db, user_id)]


@router.get("/export")
def export(user_id: CurrentUserId, db: DB):
    """Download everything we store about the user (PRD: data export)."""
    from app.applications.service import export_all  # lazy: the applications module imports a lot

    u = db.get(User, user_id)
    if u is None:
        raise ApiError.not_found("User")
    audit.record(db, user_id, audit_types.DATA_EXPORTED)
    apps = [a.model_dump(mode="json", by_alias=True) for a in export_all(db, user_id)]
    body = ExportResponse(exported_at=utcnow(), user=UserDto.of(u), applications=apps)
    return JSONResponse(body.model_dump(mode="json", by_alias=True),
                        headers={"Content-Disposition": 'attachment; filename="job-tracker-export.json"'})


@router.delete("")
def delete(user_id: CurrentUserId, db: DB):
    """Permanently deletes the account; applications, events, tokens and security events cascade in the database."""
    u = _load(db, user_id)
    db.delete(u)
    db.flush()
    audit_log.info("account_deleted userId=%s", u.id)
    return {"status": "deleted"}
