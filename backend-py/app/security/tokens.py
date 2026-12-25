"""HS256 bearer tokens, compatible with the ones the Java backend issued (same secret, issuer and claims), so people
stay signed in across the switch. One token type serves the dashboard and the extension.

Claims: iss=jobtracker, sub=<user id>, iat, exp, email, ver=<users.token_version>. A token is only valid while
"ver" equals the user's current token_version: changing / resetting the password or "log out everywhere" bumps it.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated

import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import DB
from app.errors import ApiError
from app.models import User


@dataclass(frozen=True)
class IssuedToken:
    value: str
    expires_at: datetime


def _key() -> bytes:
    key = get_settings().jwt_secret.encode("utf-8")
    if len(key) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 bytes")
    return key


def issue(user: User) -> IssuedToken:
    s = get_settings()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    expires = now + s.jwt_ttl
    claims = {"iss": s.jwt_issuer, "sub": str(user.id), "iat": int(now.timestamp()), "exp": int(expires.timestamp()),
              "email": user.email, "ver": user.token_version}
    return IssuedToken(jwt.encode(claims, _key(), algorithm="HS256"), expires)


def _unauthorized() -> ApiError:
    return ApiError(401, "UNAUTHORIZED", "Sign in to continue")


def user_id_from_token(db: Session, token: str) -> uuid.UUID:
    try:
        claims = jwt.decode(token, _key(), algorithms=["HS256"], issuer=get_settings().jwt_issuer,
                            options={"require": ["sub", "exp", "iss"]}, leeway=60)
        user_id = uuid.UUID(claims["sub"])
        ver = claims.get("ver")
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        raise _unauthorized()
    current = db.scalar(select(User.token_version).where(User.id == user_id))
    if current is None or not isinstance(ver, int) or ver != current:
        raise _unauthorized()  # revoked (password changed, signed out everywhere) or account deleted
    return user_id


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    if header[:7].lower() != "bearer ":
        return None
    token = header[7:].strip()
    return token or None


def current_user_id(request: Request, db: DB) -> uuid.UUID:
    """FastAPI dependency: the signed-in user's id (401 problem JSON otherwise)."""
    token = bearer_token(request)
    if token is None:
        raise _unauthorized()
    return user_id_from_token(db, token)


CurrentUserId = Annotated[uuid.UUID, Depends(current_user_id)]
