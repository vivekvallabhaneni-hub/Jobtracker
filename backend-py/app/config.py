"""Settings, read from environment variables (and from a git-ignored .env file in the project or backend folder).

Variable names and defaults are the same as the Java backend's application.yml, so one .env serves both.
Real environment variables win over the .env file.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

_HERE = Path(__file__).resolve().parent.parent  # backend-py/
for candidate in (_HERE.parent / ".env", _HERE / ".env"):
    if candidate.is_file():
        load_dotenv(candidate, override=False)


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return default if value is None else value


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def parse_duration(text: str) -> timedelta:
    """'7d', '15m', '12h', '30s', '500ms' or ISO-8601 'PT15M' / 'P7D' (the forms Spring accepts)."""
    s = text.strip()
    m = re.fullmatch(r"(\d+)\s*(ms|s|m|h|d)", s, re.IGNORECASE)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        return {"ms": timedelta(milliseconds=n), "s": timedelta(seconds=n), "m": timedelta(minutes=n),
                "h": timedelta(hours=n), "d": timedelta(days=n)}[unit]
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?", s, re.IGNORECASE)
    if m and any(m.groups()):
        d, h, mi, sec = m.groups()
        return timedelta(days=int(d or 0), hours=int(h or 0), minutes=int(mi or 0), seconds=float(sec or 0))
    raise ValueError(f"Not a duration: {text!r}")


def _db_url() -> str:
    """DB_URL may be a JDBC URL (jdbc:postgresql://host:5432/db, as in .env.example) or a SQLAlchemy URL."""
    # An empty value (e.g. "DB_URL=" left blank in .env) means "use the local default".
    raw = _env("DB_URL").strip() or "jdbc:postgresql://localhost:5432/jobtracker"
    user = _env("DB_USERNAME").strip() or "jobtracker"
    password = _env("DB_PASSWORD") or "jobtracker"
    sslmode = _env("DB_SSLMODE").strip()  # "require" for hosted databases such as Supabase
    if raw.startswith("jdbc:postgresql://"):
        rest = raw[len("jdbc:postgresql://"):].split("?", 1)[0]
        from urllib.parse import quote
        url = f"postgresql+psycopg://{quote(user, safe='')}:{quote(password, safe='')}@{rest}"
    elif raw.startswith("postgresql://"):
        url = "postgresql+psycopg://" + raw[len("postgresql://"):]
    else:
        url = raw
    if sslmode and _env("DB_URL").strip() and "sslmode=" not in url:  # never for the local default
        url += ("&" if "?" in url else "?") + "sslmode=" + sslmode
    return url


@dataclass
class Settings:
    profile: str = field(default_factory=lambda: _env("APP_PROFILE", _env("SPRING_PROFILES_ACTIVE", "")))
    db_url: str = field(default_factory=_db_url)
    server_port: int = field(default_factory=lambda: int(_env("SERVER_PORT", "8080")))
    # How to find the client's address behind a proxy (it is what the login rate limits count):
    #   none      - the TCP peer (no proxy in front)
    #   last      - the LAST X-Forwarded-For entry: the one your hosting's proxy added (Render, most PaaS); a client
    #               can only put fake entries in front of it
    #   framework - the FIRST entry; ONLY behind your own proxy that overwrites the header (otherwise it can be forged)
    forward_headers: str = field(default_factory=lambda: _env("FORWARD_HEADERS", "none"))

    frontend_url: str = field(default_factory=lambda: _env("FRONTEND_URL", "http://localhost:5173"))
    jwt_secret: str = field(default_factory=lambda: _env("JWT_SECRET", "dev-only-secret-change-me-0123456789abcdefghijklmnop"))
    jwt_ttl: timedelta = field(default_factory=lambda: parse_duration(_env("JWT_TTL", "7d")))
    jwt_issuer: str = "jobtracker"

    google_client_id: str = field(default_factory=lambda: _env("GOOGLE_CLIENT_ID", ""))

    gmail_client_id: str = field(default_factory=lambda: _env("GMAIL_CLIENT_ID", _env("GOOGLE_CLIENT_ID", "")))
    gmail_client_secret: str = field(default_factory=lambda: _env("GMAIL_CLIENT_SECRET", ""))
    # On Render, RENDER_EXTERNAL_URL (https://<service>.onrender.com) is set automatically and gives the default.
    gmail_redirect_uri: str = field(default_factory=lambda: _env("GMAIL_REDIRECT_URI").strip() or (
        (_env("RENDER_EXTERNAL_URL").strip().rstrip("/") or "http://localhost:8080") + "/api/v1/gmail/callback"))
    gmail_encryption_key: str = field(default_factory=lambda: _env("GMAIL_ENCRYPTION_KEY", ""))
    gmail_scheduler_enabled: bool = field(default_factory=lambda: _bool("GMAIL_SCHEDULER_ENABLED", True))
    gmail_sync_interval: timedelta = field(default_factory=lambda: parse_duration(_env("GMAIL_SYNC_INTERVAL", "15m")))

    mail_enabled: bool = field(default_factory=lambda: _bool("MAIL_ENABLED", True))
    mail_from: str = field(default_factory=lambda: _env("MAIL_FROM", "Job Tracker <no-reply@jobtracker.local>"))
    mail_host: str = field(default_factory=lambda: _env("MAIL_HOST", "localhost"))
    mail_port: int = field(default_factory=lambda: int(_env("MAIL_PORT", "1025")))
    mail_username: str = field(default_factory=lambda: _env("MAIL_USERNAME", ""))
    mail_password: str = field(default_factory=lambda: _env("MAIL_PASSWORD", ""))
    mail_smtp_auth: bool = field(default_factory=lambda: _bool("MAIL_SMTP_AUTH", False))
    mail_starttls: bool = field(default_factory=lambda: _bool("MAIL_STARTTLS", False))

    # Dashboard + extension origins (patterns allowed, e.g. chrome-extension://*).
    cors_allowed_origins: str = field(default_factory=lambda: _env("CORS_ALLOWED_ORIGINS", "http://localhost:5173,chrome-extension://*"))

    # Tests only: switch the in-memory rate limits off.
    rate_limits_enabled: bool = field(default_factory=lambda: _bool("RATE_LIMITS_ENABLED", True))

    @property
    def is_prod(self) -> bool:
        return "prod" in [p.strip() for p in self.profile.split(",")]


@lru_cache
def get_settings() -> Settings:
    return Settings()
