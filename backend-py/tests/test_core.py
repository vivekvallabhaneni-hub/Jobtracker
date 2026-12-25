"""The shared plumbing: startup migrations, health, ping, auth errors, CORS and headers."""
from sqlalchemy import text

from app.db import engine
from app.jsonutil import iso_z
from tests.conftest import bearer, new_user_token


def test_migrations_build_the_whole_schema(client):
    with engine().connect() as c:
        versions = [r[0] for r in c.execute(text("SELECT version FROM schema_migrations ORDER BY version"))]
        tables = {r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))}
        without_rls = c.execute(text("SELECT count(*) FROM pg_tables WHERE schemaname='public' AND NOT rowsecurity")).scalar()
    assert versions == [1, 2, 3, 4, 5, 6, 7, 8]
    assert without_rls == 0  # V8: nothing readable through a hosted database's public web API
    assert {"users", "applications", "application_events", "companies", "email_messages", "connected_accounts",
            "application_email_mappings", "audit_events", "password_reset_tokens", "email_verification_tokens"} <= tables


def test_health_and_ping_are_public(client):
    assert client.get("/actuator/health").json() == {"groups": ["liveness", "readiness"], "status": "UP"}
    body = client.get("/api/v1/ping").json()
    assert body["status"] == "ok" and body["time"].endswith("Z")


def test_responses_carry_security_headers(client):
    h = client.get("/api/v1/ping").headers
    assert h["X-Frame-Options"] == "DENY"
    assert h["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert h["Referrer-Policy"] == "no-referrer"


def test_cors_allows_the_dashboard_and_the_extension_only(client):
    ok = client.options("/api/v1/ping", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    ext = client.options("/api/v1/ping", headers={"Origin": "chrome-extension://abcdefgh", "Access-Control-Request-Method": "POST"})
    assert ext.headers.get("access-control-allow-origin") == "chrome-extension://abcdefgh"
    bad = client.options("/api/v1/ping", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_tokens_are_checked(client):
    from fastapi import APIRouter
    from app.security.tokens import CurrentUserId
    r = APIRouter()

    @r.get("/api/v1/_whoami")
    def whoami(user_id: CurrentUserId):
        return {"id": str(user_id)}

    client.app.include_router(r)
    assert client.get("/api/v1/_whoami").status_code == 401
    unauthorized = client.get("/api/v1/_whoami", headers=bearer("not-a-token"))
    assert unauthorized.status_code == 401
    assert unauthorized.json()["code"] == "UNAUTHORIZED"
    assert unauthorized.headers["content-type"].startswith("application/problem+json")
    assert client.get("/api/v1/_whoami", headers=bearer(new_user_token())).status_code == 200


def test_times_are_sent_like_jackson():
    from datetime import datetime, timezone
    assert iso_z(datetime(2026, 12, 25, 4, 45, 12, 656000, tzinfo=timezone.utc)) == "2026-12-25T04:45:12.656Z"
    assert iso_z(datetime(2026, 12, 25, 4, 45, 12, tzinfo=timezone.utc)) == "2026-12-25T04:45:12Z"
