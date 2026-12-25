"""With APP_PROFILE=prod (or SPRING_PROFILES_ACTIVE=prod) the application refuses to start while any development
default is still in place (known JWT secret, default database password, http:// dashboard, wildcard CORS, mail
disabled). A misconfigured production server fails loudly instead of running with guessable secrets.
"""
from __future__ import annotations

import os

from sqlalchemy.engine import make_url


def _db_password(settings) -> str:
    try:
        password = make_url(settings.db_url).password
    except Exception:  # noqa: BLE001 - an unparsable URL fails at connect time anyway
        password = None
    return password if password is not None else os.environ.get("DB_PASSWORD", "")


def check(settings) -> None:
    """Called at startup; does nothing outside the "prod" profile."""
    if not settings.is_prod:
        return
    found = problems(settings, _db_password(settings))
    if found:
        raise RuntimeError("Refusing to start in production with an insecure configuration:\n - " + "\n - ".join(found))


def problems(settings, db_password: str | None) -> list[str]:
    found: list[str] = []
    secret = settings.jwt_secret
    if secret is None or secret.startswith("dev-only") or len(secret.encode("utf-8")) < 32:
        found.append("JWT_SECRET must be set to a random value of at least 32 bytes (the built-in development default is public)")
    if db_password is None or db_password.strip() == "" or db_password == "jobtracker":
        found.append("DB_PASSWORD must be set to a strong password (not the development default)")
    if settings.frontend_url is None or not settings.frontend_url.startswith("https://"):
        found.append("FRONTEND_URL must be an https:// address (links in emails must not travel over plain HTTP)")
    origins = settings.cors_allowed_origins or ""
    if "*" in origins or "localhost" in origins:
        found.append("CORS_ALLOWED_ORIGINS must list only your real dashboard origin and chrome-extension://<published-extension-id> "
                     "(no wildcards, no localhost)")
    if not settings.mail_enabled:
        found.append("MAIL_ENABLED must be true (email verification and password reset need a real SMTP server)")
    gmail_on = bool(settings.gmail_client_id and settings.gmail_client_id.strip())
    if gmail_on:
        if not (settings.gmail_encryption_key or "").strip():
            found.append("GMAIL_ENCRYPTION_KEY must be set (base64 of 32 random bytes) so Google tokens are encrypted with their own key")
        if not (settings.gmail_redirect_uri or "").startswith("https://"):
            found.append("GMAIL_REDIRECT_URI must be an https:// address")
    return found
