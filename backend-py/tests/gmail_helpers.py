"""Shared steps for the Gmail API tests."""
from __future__ import annotations

import pytest

from app.gmail import client as gmail_client
from tests.conftest import bearer
from tests.fake_gmail import FakeGmail


@pytest.fixture()
def gmail():
    fake = FakeGmail()
    gmail_client.set_client(fake)
    yield fake
    gmail_client.set_client(None)


def connect(client, token: str) -> None:
    url = client.post("/api/v1/gmail/connect", headers=bearer(token)).json()["url"]
    state = url[url.index("state=") + 6:]
    r = client.get("/api/v1/gmail/callback", params={"code": "good-code", "state": state}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "http://localhost:5173/settings?gmail=connected"


def sync(client, token: str) -> dict:
    r = client.post("/api/v1/gmail/sync", headers=bearer(token))
    assert r.status_code == 200, r.text
    return r.json()


def create_app(client, token: str, company: str, title: str, platform: str = "NAUKRI", **extra) -> str:
    r = client.post("/api/v1/applications", headers=bearer(token), json={"companyName": company, "jobTitle": title, "platform": platform, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def application(client, token: str, app_id: str) -> dict:
    r = client.get(f"/api/v1/applications/{app_id}", headers=bearer(token))
    assert r.status_code == 200, r.text
    return r.json()


def apps(client, token: str) -> list[dict]:
    r = client.get("/api/v1/applications", params={"size": 50}, headers=bearer(token))
    assert r.status_code == 200, r.text
    return r.json()["items"]


def emails(client, token: str, state: str | None = None) -> list[dict]:
    r = client.get("/api/v1/gmail/emails", params={"state": state} if state else None, headers=bearer(token))
    assert r.status_code == 200, r.text
    return r.json()
