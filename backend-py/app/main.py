"""The Job Tracker API (FastAPI). Run: uvicorn app.main:app --port 8080  (see README.md)

Same URLs, JSON and error format as the Java backend it replaces, so the dashboard and the extension work unchanged.
Public: /actuator/health, /api/v1/ping, /api/v1/auth/*, /api/v1/gmail/callback. Everything else needs
"Authorization: Bearer <token>" (enforced per endpoint by the CurrentUserId dependency).
"""
from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app import errors
from app.config import get_settings
from app.db import engine
from app.migrate import migrate
from app.security import request_info

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-5s %(name)s : %(message)s")
log = logging.getLogger("app")


def _origin_regex(patterns: str) -> str:
    """'http://localhost:5173,chrome-extension://*' -> one regex (Spring's allowedOriginPatterns: * = any part)."""
    parts = [p.strip() for p in patterns.split(",") if p.strip()]
    return "^(" + "|".join(re.escape(p).replace(r"\*", "[^/]*") for p in parts) + ")$"


_prepared = False


def prepare() -> None:
    """Production check + migrations, once per process. Called by the lifespan, and by api/index.py at a serverless
    cold start (a host may not send lifespan events)."""
    global _prepared
    if _prepared:
        return
    from app.security.production_guard import check as production_check
    production_check(get_settings())
    applied = migrate(engine())
    if applied:
        log.info("Applied migrations: %s", applied)
    _prepared = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    prepare()
    from app.gmail import scheduler
    scheduler.start()
    log.info("Job Tracker API ready")
    try:
        yield
    finally:
        scheduler.stop()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Job Tracker API", lifespan=lifespan, docs_url=None if s.is_prod else "/docs",
                  redoc_url=None, openapi_url=None if s.is_prod else "/openapi.json")
    errors.install(app)

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        token = request_info.current_request.set(request)
        try:
            response = await call_next(request)
        finally:
            request_info.current_request.reset(token)
        h = response.headers
        h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")  # the API only returns JSON
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=(), payment=()")
        h.setdefault("Cache-Control", "no-cache, no-store, max-age=0, must-revalidate")
        h.setdefault("Pragma", "no-cache")
        h.setdefault("Expires", "0")
        if request.url.scheme == "https":
            h.setdefault("Strict-Transport-Security", "max-age=31536000 ; includeSubDomains")
        return response

    app.add_middleware(CORSMiddleware, allow_origin_regex=_origin_regex(s.cors_allowed_origins),
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type"], max_age=3600)

    @app.get("/actuator/health")
    def health():
        return {"groups": ["liveness", "readiness"], "status": "UP"}

    @app.get("/api/v1/ping")
    def ping():
        """Lightweight connectivity check used by the dashboard and the extension."""
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        return {"status": "ok", "time": now}

    from app.applications.router import router as applications
    from app.auth.router import router as auth
    from app.gmail.router import router as gmail
    from app.users.router import router as users
    from app.cron import router as cron
    for r in (auth, users, applications, gmail, cron):
        app.include_router(r)
    return app


app = create_app()
