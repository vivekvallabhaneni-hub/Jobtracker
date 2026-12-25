"""Port of EnrichmentApiTest.java: enrichment runs synchronously after the save (app.enrichment.async=false) and pages
come from a stub fetcher instead of the network."""
from __future__ import annotations

import pytest

from app.enrichment import service as enrichment_service
from app.enrichment import trigger
from app.enrichment.fetcher import FetchedPage, parse_html
from tests.conftest import bearer, new_user_token

BASE = "/api/v1/applications"

# Serves canned pages instead of touching the network. An absent entry simulates a login wall (HTTP 999).
PAGES: dict[str, str] = {}


class StubFetcher:
    def fetch(self, url: str) -> FetchedPage:
        html = PAGES.get(url)
        if html is None:
            return FetchedPage(url, 999, None)
        return FetchedPage(url, 200, parse_html(html))


@pytest.fixture(autouse=True)
def _stub_fetcher(monkeypatch):
    monkeypatch.setattr(trigger, "ASYNC", False)
    enrichment_service.set_fetcher(StubFetcher())
    yield
    enrichment_service.set_fetcher(None)


def create(client, token, body):
    return client.post(BASE, headers=bearer(token), json=body)


def test_link_only_application_is_filled_in_from_the_job_page(client):
    PAGES["https://careers.initech.example/jobs/42"] = """
        <html><head><script type="application/ld+json">{"@type":"JobPosting","title":"Site Reliability Engineer",
          "hiringOrganization":{"name":"Initech"},"employmentType":"FULL_TIME",
          "jobLocation":{"address":{"addressLocality":"Mumbai"}}}</script></head><body></body></html>"""
    token = new_user_token()

    # no company, no title: only the link
    r = create(client, token, {"platform": "CAREER_PAGE", "jobUrl": "https://careers.initech.example/jobs/42",
                               "captureSource": "EXTENSION_AUTO"})
    assert r.status_code == 201
    id_ = r.json()["id"]

    # enrichment ran right after the save
    d = client.get(f"{BASE}/{id_}", headers=bearer(token)).json()
    assert d["companyName"] == "Initech"
    assert d["jobTitle"] == "Site Reliability Engineer"
    assert d["location"] == "Mumbai"
    assert d["needsCompany"] is False
    assert d["needsTitle"] is False
    assert [e["source"] for e in d["events"] if e["type"] == "DETAILS_UPDATED"] == ["SYSTEM"]


def test_unreadable_pages_stay_flagged_until_the_user_fills_them_in(client):
    # not in the stub's pages -> behaves like a login wall
    token = new_user_token()
    r = create(client, token, {"platform": "LINKEDIN", "jobUrl": "https://www.linkedin.com/jobs/view/555/", "externalJobId": "555"})
    assert r.status_code == 201
    assert r.json()["jobTitle"] == "Role not detected"
    assert r.json()["companyName"] == "Unknown company"
    id_ = r.json()["id"]

    assert client.get(BASE, headers=bearer(token)).json()["items"][0]["needsDetails"] is True
    assert client.get(f"{BASE}/summary", headers=bearer(token)).json()["stats"]["needsDetails"] == 1

    r = client.post(f"{BASE}/{id_}/enrich", headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["outcome"] == "LOGIN_REQUIRED"
    assert r.json()["application"]["needsTitle"] is True

    # the user fills in only the role: company is still flagged
    r = client.patch(f"{BASE}/{id_}", headers=bearer(token), json={"jobTitle": "SDE II"})
    assert r.json()["needsTitle"] is False
    assert r.json()["needsCompany"] is True
    r = client.patch(f"{BASE}/{id_}", headers=bearer(token), json={"companyName": "Fixture Corp"})
    assert r.json()["needsCompany"] is False
    assert client.get(f"{BASE}/summary", headers=bearer(token)).json()["stats"]["needsDetails"] == 0


def test_company_is_guessed_from_own_website_and_without_a_link_details_are_required(client):
    token = new_user_token()
    r = create(client, token, {"platform": "CAREER_PAGE", "jobUrl": "https://careers.globex.example/apply/9"})
    assert r.status_code == 201
    assert r.json()["companyName"] == "Globex"
    assert r.json()["needsCompany"] is True  # guessed, not confirmed

    r = create(client, token, {"platform": "CAREER_PAGE", "companyName": "Acme"})
    assert r.status_code == 400
    assert r.json()["code"] == "DETAILS_REQUIRED"


def test_enrich_is_scoped_to_the_owner(client):
    owner = new_user_token()
    other = new_user_token()
    r = create(client, owner, {"platform": "OTHER", "jobUrl": "https://example.com/jobs/1"})
    assert r.status_code == 201
    assert client.post(f"{BASE}/{r.json()['id']}/enrich", headers=bearer(other)).status_code == 404


# ---- beyond the Java test

def test_enrich_outcomes_and_attempt_limit(client):
    token = new_user_token()
    r = create(client, token, {"platform": "OTHER", "jobUrl": "https://example.com/jobs/limit"})
    id_ = r.json()["id"]  # attempt 1 ran after the save
    outcomes = [client.post(f"{BASE}/{id_}/enrich", headers=bearer(token)).json()["outcome"] for _ in range(5)]
    assert outcomes == ["LOGIN_REQUIRED"] * 4 + ["TOO_MANY_ATTEMPTS"]

    done = create(client, token, {"platform": "OTHER", "companyName": "A", "jobTitle": "B", "jobUrl": "https://example.com/jobs/ok"})
    assert client.post(f"{BASE}/{done.json()['id']}/enrich", headers=bearer(token)).json()["outcome"] == "NOT_NEEDED"


def test_an_unsafe_link_is_blocked_by_the_real_fetcher(client):
    enrichment_service.set_fetcher(None)  # the real SafePageFetcher; the address is refused before any request
    token = new_user_token()
    r = create(client, token, {"platform": "OTHER", "jobUrl": "http://127.0.0.1/admin"})
    assert client.post(f"{BASE}/{r.json()['id']}/enrich", headers=bearer(token)).json()["outcome"] == "BLOCKED"


def test_enrichment_waits_for_the_commit_and_is_dropped_on_rollback():
    from app.db import session_scope
    calls = []
    original = trigger.run
    trigger.run = calls.append
    try:
        import uuid
        with session_scope() as db:
            trigger.after_commit(db, uuid.UUID(int=1))
            assert calls == []
        assert calls == [uuid.UUID(int=1)]
        with pytest.raises(RuntimeError):
            with session_scope() as db:
                trigger.after_commit(db, uuid.UUID(int=2))
                raise RuntimeError("boom")
        assert calls == [uuid.UUID(int=1)]
    finally:
        trigger.run = original
