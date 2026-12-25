"""Settings that matter when hosted (Render): the client address behind the proxy and the Gmail callback address."""
from starlette.requests import Request

from app.config import Settings
from app.security import request_info


def _request(xff: list[str]) -> Request:
    headers = [(b"x-forwarded-for", v.encode()) for v in xff]
    return Request({"type": "http", "headers": headers, "client": ("10.0.0.9", 1234)})


def _ip(monkeypatch, mode: str, xff: list[str]) -> str:
    s = Settings()
    s.forward_headers = mode
    monkeypatch.setattr(request_info, "get_settings", lambda: s)
    token = request_info.current_request.set(_request(xff))
    try:
        return request_info.ip()
    finally:
        request_info.current_request.reset(token)


def test_last_mode_takes_the_address_the_hosting_proxy_added(monkeypatch):
    # A client that sends its own X-Forwarded-For can only add entries in front of the proxy's.
    assert _ip(monkeypatch, "last", ["1.2.3.4, 203.0.113.7"]) == "203.0.113.7"
    assert _ip(monkeypatch, "last", ["1.2.3.4", "203.0.113.7"]) == "203.0.113.7"
    assert _ip(monkeypatch, "last", ["203.0.113.7"]) == "203.0.113.7"


def test_header_ignored_unless_enabled_and_framework_takes_the_first(monkeypatch):
    assert _ip(monkeypatch, "none", ["1.2.3.4"]) == "10.0.0.9"
    assert _ip(monkeypatch, "last", []) == "10.0.0.9"
    assert _ip(monkeypatch, "framework", ["1.2.3.4, 203.0.113.7"]) == "1.2.3.4"


def test_gmail_callback_defaults_to_the_render_address(monkeypatch):
    monkeypatch.delenv("GMAIL_REDIRECT_URI", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://jobtracker-api.onrender.com/")
    assert Settings().gmail_redirect_uri == "https://jobtracker-api.onrender.com/api/v1/gmail/callback"
    monkeypatch.setenv("GMAIL_REDIRECT_URI", "https://api.example.com/api/v1/gmail/callback")
    assert Settings().gmail_redirect_uri == "https://api.example.com/api/v1/gmail/callback"
    monkeypatch.delenv("GMAIL_REDIRECT_URI")
    monkeypatch.delenv("RENDER_EXTERNAL_URL")
    assert Settings().gmail_redirect_uri == "http://localhost:8080/api/v1/gmail/callback"


def test_cron_endpoint_is_off_without_a_secret_and_needs_the_exact_one(client, monkeypatch):
    from app.gmail import sync as sync_module
    calls = []
    monkeypatch.setattr(sync_module, "sync_all", lambda: calls.append(1))
    monkeypatch.delenv("CRON_SECRET", raising=False)
    assert client.get("/api/v1/cron/gmail-sync").status_code == 404
    monkeypatch.setenv("CRON_SECRET", "s3cret-value-for-tests")
    assert client.get("/api/v1/cron/gmail-sync").status_code == 401
    assert client.get("/api/v1/cron/gmail-sync", headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = client.get("/api/v1/cron/gmail-sync", headers={"Authorization": "Bearer s3cret-value-for-tests"})
    assert ok.status_code == 200 and ok.json() == {"status": "done"} and calls == [1]


def test_vercel_entry_point_exposes_the_app():
    import importlib
    index = importlib.import_module("api.index")
    from app.main import app
    assert index.app is app
