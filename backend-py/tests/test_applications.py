"""Port of ApplicationApiTest.java."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.enrichment import service as enrichment_service
from app.enrichment import trigger
from app.enrichment.fetcher import FetchedPage
from tests.conftest import bearer, new_user_token

BASE = "/api/v1/applications"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Applications saved from a link only are enriched after commit: keep that offline and synchronous."""
    monkeypatch.setattr(trigger, "ASYNC", False)
    enrichment_service.set_fetcher(type("Stub", (), {"fetch": lambda self, url: FetchedPage(url, 999, None)})())
    yield
    enrichment_service.set_fetcher(None)


def create(client, token, body, **params):
    return client.post(BASE, headers=bearer(token), json=body, params=params or None)


def create_id(client, token, body) -> str:
    r = create(client, token, body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_create_list_and_get_with_timeline(client):
    token = new_user_token()
    id_ = create_id(client, token, {
        "companyName": "Google LLC", "jobTitle": "Software Development Engineer", "platform": "LINKEDIN",
        "jobUrl": "https://www.linkedin.com/jobs/view/4087231956/?trk=abc&utm_source=x", "externalJobId": "4087231956",
        "location": "Bengaluru", "jobType": "FULL_TIME", "captureSource": "EXTENSION_AUTO"})

    r = client.get(f"{BASE}/{id_}", headers=bearer(token))
    assert r.status_code == 200
    body = r.json()
    assert body["companyName"] == "Google LLC"
    assert body["status"] == "APPLIED"
    assert body["jobUrl"] == "https://www.linkedin.com/jobs/view/4087231956"
    assert len(body["events"]) == 1
    assert body["events"][0]["source"] == "EXTENSION"

    r = client.get(BASE, headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["totalItems"] == 1
    assert r.json()["items"][0]["latestEvent"]["description"] == "Application submitted on LinkedIn (captured automatically)"


def test_users_cannot_see_each_others_applications(client):
    alice = new_user_token()
    bob = new_user_token()
    id_ = create_id(client, alice, {"companyName": "Zoho", "jobTitle": "MTS", "platform": "CAREER_PAGE"})

    assert client.get(f"{BASE}/{id_}", headers=bearer(bob)).status_code == 404
    assert client.delete(f"{BASE}/{id_}", headers=bearer(bob)).status_code == 404
    assert client.get(BASE, headers=bearer(bob)).json()["totalItems"] == 0


def test_duplicates_are_detected_and_saved_jobs_are_promoted(client):
    token = new_user_token()
    body = {"companyName": "Razorpay", "jobTitle": "Backend Engineer", "platform": "NAUKRI", "externalJobId": "N-123"}
    id_ = create_id(client, token, body)

    r = create(client, token, body)
    assert r.status_code == 409
    assert r.json()["code"] == "DUPLICATE_APPLICATION"
    assert r.json()["existingApplicationId"] == id_
    assert r.json()["matchedBy"] == "EXTERNAL_JOB_ID"

    r = client.get(f"{BASE}/lookup", headers=bearer(token), params={"platform": "naukri", "externalJobId": "N-123"})
    assert r.json()["match"]["id"] == id_

    # explicit re-application is allowed
    assert create(client, token, body, allowDuplicate="true").status_code == 201

    # saved first, then submitted -> the same record is promoted, no duplicate
    saved_id = create_id(client, token, {"companyName": "Swiggy", "jobTitle": "SDE I", "platform": "INSTAHYRE",
                                         "jobUrl": "https://www.instahyre.com/job-1", "status": "SAVED"})
    r = create(client, token, {"companyName": "Swiggy", "jobTitle": "SDE I", "platform": "INSTAHYRE",
                               "jobUrl": "https://www.instahyre.com/job-1#apply", "captureSource": "EXTENSION_AUTO"})
    assert r.status_code == 200
    assert r.json()["status"] == "APPLIED"
    assert len(r.json()["events"]) == 2
    assert r.json()["id"] == saved_id


def test_status_changes_feed_timeline_views_and_stats(client):
    token = new_user_token()
    a = create_id(client, token, {"companyName": "PhonePe", "jobTitle": "Java Developer", "platform": "INDEED"})
    create_id(client, token, {"companyName": "CRED", "jobTitle": "SWE Intern", "platform": "CUTSHORT", "jobType": "INTERNSHIP"})

    r = client.patch(f"{BASE}/{a}/status", headers=bearer(token), json={"status": "INTERVIEW", "note": "Round 1 booked"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "INTERVIEW"
    assert body["events"][1]["fromStatus"] == "APPLIED"
    assert body["events"][1]["toStatus"] == "INTERVIEW"
    assert body["events"][1]["source"] == "USER"

    assert client.get(BASE, params={"view": "interview"}, headers=bearer(token)).json()["totalItems"] == 1
    assert client.get(BASE, params={"q": "cre"}, headers=bearer(token)).json()["items"][0]["companyName"] == "CRED"

    s = client.get(f"{BASE}/summary", headers=bearer(token)).json()
    assert s["views"]["all"] == 2
    assert s["views"]["interview"] == 1
    assert s["stats"]["total"] == 2
    assert s["stats"]["interviewRatePercent"] == 50
    assert s["stats"]["awaitingResponse"] == 1

    assert client.post(f"{BASE}/{a}/archive", headers=bearer(token)).json()["archived"] is True
    s = client.get(f"{BASE}/summary", headers=bearer(token)).json()
    assert s["views"]["all"] == 1
    assert s["views"]["archived"] == 1

    assert client.delete(f"{BASE}/{a}", headers=bearer(token)).status_code == 204
    assert client.get(f"{BASE}/{a}", headers=bearer(token)).status_code == 404


def test_every_platform_is_tracked_by_site(client):
    token = new_user_token()
    # any company career site: the site is derived from the job URL
    r = create(client, token, {"companyName": "Acme", "jobTitle": "Data Engineer", "platform": "CAREER_PAGE",
                               "jobUrl": "https://WWW.Careers.Acme.com/jobs/42?utm_source=x", "captureSource": "EXTENSION_AUTO"})
    assert r.status_code == 201
    assert r.json()["sourceSite"] == "careers.acme.com"
    assert r.json()["events"][0]["description"] == "Application submitted on careers.acme.com (captured automatically)"

    # newly named boards
    r = create(client, token, {"companyName": "Unacademy", "jobTitle": "SDE Intern", "platform": "INTERNSHALA",
                               "sourceSite": "internshala.com"})
    assert r.status_code == 201
    assert r.json()["platform"] == "INTERNSHALA"
    assert r.json()["sourceSite"] == "internshala.com"

    r = client.get(BASE, params={"platform": "internshala"}, headers=bearer(token)).json()
    assert r["totalItems"] == 1
    assert r["items"][0]["sourceSite"] == "internshala.com"


def test_only_web_links_can_be_stored_as_job_urls(client):
    token = new_user_token()
    # "javascript:" / "data:" links would run code when the dashboard renders them as clickable links
    for bad in ("javascript:alert(document.cookie)", "data:text/html,<script>1</script>", "file:///etc/passwd",
                "//evil.example/x", "not a url"):
        r = create(client, token, {"companyName": "X", "jobTitle": "Y", "platform": "OTHER", "jobUrl": bad})
        assert r.status_code == 400, bad
        assert r.json()["code"] == "INVALID_URL", bad
    id_ = create_id(client, token, {"companyName": "X", "jobTitle": "Y", "platform": "OTHER", "jobUrl": "https://example.com/jobs/1"})
    r = client.patch(f"{BASE}/{id_}", headers=bearer(token), json={"jobUrl": "javascript:alert(1)"})
    assert r.status_code == 400
    assert r.json()["code"] == "INVALID_URL"
    # a lookup with a junk link is just "no match", not an error
    r = client.get(f"{BASE}/lookup", params={"jobUrl": "javascript:alert(1)"}, headers=bearer(token))
    assert r.status_code == 200
    assert r.json().get("match") is None


def test_manual_events_and_edits(client):
    token = new_user_token()
    id_ = create_id(client, token, {"companyName": "Atlassian", "jobTitle": "SE Graduate", "platform": "CAREER_PAGE"})

    r = client.post(f"{BASE}/{id_}/events", headers=bearer(token), json={"description": "Assessment completed"})
    assert r.status_code == 201
    assert r.json()["events"][1]["type"] == "NOTE"

    r = client.patch(f"{BASE}/{id_}", headers=bearer(token), json={"notes": "Referred by Priya", "location": "Remote"})
    assert r.json()["notes"] == "Referred by Priya"
    assert r.json()["location"] == "Remote"
    assert r.json()["jobTitle"] == "SE Graduate"


def test_two_simultaneous_saves_of_the_same_job_give_one_record_and_a_proper_duplicate_answer(client):
    token = new_user_token()
    body = {"companyName": "Acme Robotics", "jobTitle": "Backend Engineer", "platform": "LINKEDIN", "externalJobId": "4400110022"}

    def call(_):
        r = create(client, token, body)
        return f"{r.status_code}:{r.json()['code'] if r.status_code == 409 else ''}"

    with ThreadPoolExecutor(4) as pool:
        outcomes = list(pool.map(call, range(4)))
    assert sum(1 for o in outcomes if o.startswith("201")) == 1, outcomes
    assert all(o == "409:DUPLICATE_APPLICATION" for o in outcomes if not o.startswith("201")), outcomes
    assert client.get(BASE, headers=bearer(token)).json()["totalItems"] == 1


# ---- contract details the dashboard and the extension rely on (beyond the Java test)

def test_validation_and_json_shape(client):
    token = new_user_token()
    r = create(client, token, {"companyName": "X", "jobTitle": "Y"})
    assert r.status_code == 400
    assert r.json()["code"] == "VALIDATION_FAILED"
    assert r.json()["errors"] == {"platform": "must not be null"}

    r = create(client, token, {"companyName": "X" * 256, "jobTitle": "Y", "platform": "OTHER"})
    assert r.json()["errors"] == {"companyName": "size must be between 0 and 255"}

    id_ = create_id(client, token, {"companyName": "Acme", "jobTitle": "Dev", "platform": "OTHER",
                                    "applicationDate": "2026-03-01T10:00:00Z", "status": "OFFER"})
    d = client.get(f"{BASE}/{id_}", headers=bearer(token)).json()
    assert d["applicationDate"] == "2026-03-01T10:00:00Z"
    assert [e["type"] for e in d["events"]] == ["APPLIED", "STATUS_CHANGED"]
    assert d["events"][0]["confidence"] is None
    assert set(d) == {"id", "companyName", "jobTitle", "platform", "sourceSite", "jobUrl", "location", "jobType",
                      "jobDescription", "externalJobId", "applicationDate", "status", "captureSource", "notes", "archived",
                      "createdAt", "updatedAt", "needsCompany", "needsTitle", "events"}

    page = client.get(BASE, params={"sort": "company", "page": 0, "size": 500, "from": "2026-03-01", "to": "2026-03-01"},
                      headers=bearer(token)).json()
    assert (page["page"], page["size"], page["totalItems"], page["totalPages"]) == (0, 100, 1, 1)
    assert client.get(BASE, params={"view": "nonsense"}, headers=bearer(token)).status_code == 400

    r = client.post(f"{BASE}/{id_}/events", headers=bearer(token), json={"description": "  "})
    assert r.json()["errors"] == {"description": "must not be blank"}
    r = client.patch(f"{BASE}/{id_}", headers=bearer(token), json={"jobTitle": " "})
    assert (r.status_code, r.json()["code"]) == (400, "VALIDATION_FAILED")

    lookup = client.get(f"{BASE}/lookup", headers=bearer(token)).json()
    assert lookup == {"match": None, "matchedBy": None}
    assert client.get(BASE).status_code == 401


def test_duplicate_by_url_carries_the_existing_summary(client):
    token = new_user_token()
    id_ = create_id(client, token, {"companyName": "Acme", "jobTitle": "Dev", "platform": "OTHER",
                                    "jobUrl": "https://Example.com/jobs/7/?utm_campaign=z"})
    r = create(client, token, {"companyName": "Acme", "jobTitle": "Dev", "platform": "OTHER",
                               "jobUrl": "https://example.com/jobs/7#top"})
    assert r.status_code == 409
    body = r.json()
    assert body["matchedBy"] == "JOB_URL"
    assert body["existing"]["id"] == id_
    assert body["existing"]["latestEvent"]["description"] == "Application added manually"
    lookup = client.get(f"{BASE}/lookup", params={"jobUrl": "https://example.com/jobs/7/"}, headers=bearer(token)).json()
    assert lookup["matchedBy"] == "JOB_URL" and lookup["match"]["id"] == id_


def test_normalize_url_rules():
    from app.applications.service import normalize_url, site_of
    assert normalize_url("https://WWW.Careers.Acme.com/jobs/42?utm_source=x&id=5&ref=a#x") == "https://www.careers.acme.com/jobs/42?id=5"
    assert normalize_url("http://example.com") == "http://example.com/"
    assert normalize_url("https://example.com:8443/a/") == "https://example.com:8443/a"
    assert site_of(None, "https://www.Careers.Acme.com/jobs/1") == "careers.acme.com"
    assert site_of("https://www.Foo.com/x", None) == "foo.com"
