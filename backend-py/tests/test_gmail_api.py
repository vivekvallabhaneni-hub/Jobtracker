"""Port of GmailApiTest.java: connecting Gmail and reading the inbox through the API, against a fake Google."""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db import session_scope
from app.models import ConnectedAccount
from tests.conftest import bearer, new_user_token
from tests.gmail_helpers import application, connect, create_app, emails, gmail, sync  # noqa: F401  (gmail is a fixture)

NOW = datetime.now(timezone.utc)


def later(minutes: int) -> datetime:
    return NOW + timedelta(minutes=minutes)


def email_events(detail: dict, field: str) -> list:
    return [e[field] for e in detail["events"] if e["source"] == "EMAIL"]


# ---------------------------------------------------------------- connecting

def test_connecting_stores_encrypted_tokens_and_reports_the_mailbox(client, gmail):
    token = new_user_token()
    s = client.get("/api/v1/gmail/status", headers=bearer(token)).json()
    assert s["configured"] is True and s["connected"] is False
    connect(client, token)
    s = client.get("/api/v1/gmail/status", headers=bearer(token)).json()
    assert s["connected"] is True and s["email"] == "me@gmail.test" and s["state"] == "ACTIVE"
    with session_scope() as db:
        stored = db.scalars(select(ConnectedAccount).where(ConnectedAccount.provider_email == "me@gmail.test")).first()
        assert stored.refresh_token_encrypted.startswith("v1:") and "SECRET" not in stored.refresh_token_encrypted
        assert stored.access_token_encrypted.startswith("v1:") and "AAA" not in stored.access_token_encrypted


def test_a_tampered_or_foreign_state_is_refused(client, gmail):
    token = new_user_token()
    url = client.post("/api/v1/gmail/connect", headers=bearer(token)).json()["url"]
    state = url[url.index("state=") + 6:]
    forged = str(uuid.uuid4()) + state[state.index("."):]
    r = client.get("/api/v1/gmail/callback", params={"code": "good-code", "state": forged}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "http://localhost:5173/settings?gmail=error"
    r = client.get("/api/v1/gmail/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "http://localhost:5173/settings?gmail=denied"
    assert client.get("/api/v1/gmail/status", headers=bearer(token)).json()["connected"] is False


def test_everything_else_needs_a_signed_in_user(client, gmail):
    assert client.get("/api/v1/gmail/status").status_code == 401
    assert client.post("/api/v1/gmail/sync").status_code == 401
    assert client.get("/api/v1/gmail/emails").status_code == 401


def test_syncing_without_gmail_explains_what_to_do(client, gmail):
    r = client.post("/api/v1/gmail/sync", headers=bearer(new_user_token()))
    assert r.status_code == 409 and r.json()["code"] == "GMAIL_NOT_CONNECTED"


# ---------------------------------------------------------------- reading the inbox

def test_emails_from_the_company_update_the_right_applications(client, gmail):
    token = new_user_token()
    happiest = create_app(client, token, "Happiest Minds Technologies", "Software Engineer")
    zoho_backend = create_app(client, token, "Zoho Corporation", "Backend Engineer")
    zoho_qa = create_app(client, token, "Zoho Corporation", "QA Analyst")
    connect(client, token)

    gmail.add("m1", "Happiest Minds Careers <careers@happiestminds.com>", "Thank you for applying", "We have received your application for Software Engineer.", later(1))
    gmail.add("m2", "Talent Team <hr@happiestminds.com>", "Interview invitation", "We would like to invite you for a technical interview. Please share your availability.", later(2))
    gmail.add("m3", "Happiest Minds Careers <careers@happiestminds.com>", "Update on your application", "We regret to inform you that we will not be moving forward.", later(3))
    gmail.add("m4", "Zoho Recruitment <recruitment@zoho.com>", "Your application", "We regret to inform you that we are unable to proceed with your application.", later(4))
    gmail.add("m5", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "Your application was viewed", "Congratulations, the recruiter viewed your application. Interview tips inside.", later(5))
    gmail.add("m6", "Power Co <bills@electric.example>", "Your bill is ready", "Amount due 1200", later(6))

    summary = sync(client, token)
    assert (summary["checked"], summary["updated"], summary["needsReview"], summary["ignored"]) == (6, 3, 1, 2)

    detail = application(client, token, happiest)
    assert detail["status"] == "REJECTED"
    assert email_events(detail, "type") == ["EMAIL_RECEIVED", "STATUS_CHANGED", "STATUS_CHANGED"]
    texts = email_events(detail, "description")
    assert "Happiest Minds Careers" in texts[-1] and "Update on your application" in texts[-1]

    # two Zoho applications and no role in the mail: it asks instead of guessing
    assert application(client, token, zoho_backend)["status"] == "APPLIED"
    assert application(client, token, zoho_qa)["status"] == "APPLIED"
    pending = emails(client, token)
    assert len(pending) == 1 and pending[0]["suggestedStatus"] == "REJECTED" and len(pending[0]["candidates"]) == 2
    # each email links straight to itself in the connected mailbox (the fake gives threads the id "t-<message id>")
    assert pending[0]["gmailUrl"].startswith("https://mail.google.com/mail/u/me@gmail.test/#all/t-")

    # reading the same inbox again changes nothing
    assert sync(client, token)["checked"] == 0

    # the user picks the QA application
    email_id = pending[0]["id"]
    r = client.post(f"/api/v1/gmail/emails/{email_id}/confirm", headers=bearer(token), json={"applicationId": zoho_qa})
    assert r.status_code == 204
    assert application(client, token, zoho_qa)["status"] == "REJECTED"
    assert application(client, token, zoho_backend)["status"] == "APPLIED"
    assert emails(client, token) == []
    r = client.post(f"/api/v1/gmail/emails/{email_id}/confirm", headers=bearer(token), json={"applicationId": zoho_qa})
    assert r.status_code == 409


def test_an_email_that_the_role_identifies_is_applied_without_asking(client, gmail):
    token = new_user_token()
    create_app(client, token, "Zoho Corporation", "Backend Engineer")
    qa = create_app(client, token, "Zoho Corporation", "QA Analyst")
    connect(client, token)
    gmail.add("q1", "Zoho Recruitment <recruitment@zoho.com>", "Interview for QA Analyst", "We would like to invite you for an interview for the QA Analyst role.", later(1))
    sync(client, token)
    assert application(client, token, qa)["status"] == "INTERVIEW"


def test_a_late_arriving_older_email_never_moves_an_application_backwards(client, gmail):
    token = new_user_token()
    app = create_app(client, token, "Stripe", "Backend Engineer")
    connect(client, token)
    gmail.add("s1", "Stripe Recruiting <recruiting@stripe.com>", "Interview invitation", "We would like to invite you for an interview. Please share your availability.", later(10))
    sync(client, token)
    assert application(client, token, app)["status"] == "INTERVIEW"

    gmail.add("s0", "Stripe <jobs@stripe.com>", "Thanks for applying", "We have received your application.", later(2))
    sync(client, token)
    detail = application(client, token, app)
    assert detail["status"] == "INTERVIEW"
    assert len(email_events(detail, "type")) == 2


def test_an_unrelated_companys_email_is_offered_to_the_user_not_applied(client, gmail):
    token = new_user_token()
    app = create_app(client, token, "Razorpay", "Backend Engineer")
    connect(client, token)
    gmail.add("x1", "Acme HR <hr@acme-industries.com>", "Interview invitation", "We would like to invite you for an interview. Please share your availability.", later(1))
    sync(client, token)
    assert application(client, token, app)["status"] == "APPLIED"
    pending = emails(client, token)
    assert len(pending) == 1 and pending[0]["candidates"] == []
    assert client.post(f"/api/v1/gmail/emails/{pending[0]['id']}/dismiss", headers=bearer(token)).status_code == 204
    assert emails(client, token) == []


def test_people_cannot_touch_each_others_emails(client, gmail):
    alice = new_user_token()
    create_app(client, alice, "Acme Robotics", "Engineer")
    connect(client, alice)
    gmail.add("a1", "Acme <jobs@acme-robotics-x.com>", "Interview invitation", "We would like to invite you for an interview. Please share your availability.", later(1))
    sync(client, alice)
    email_id = emails(client, alice)[0]["id"]

    bob = new_user_token()
    bob_app = create_app(client, bob, "Acme Robotics", "Engineer")
    assert emails(client, bob) == []
    assert client.post(f"/api/v1/gmail/emails/{email_id}/confirm", headers=bearer(bob), json={"applicationId": bob_app}).status_code == 404
    assert client.post(f"/api/v1/gmail/emails/{email_id}/dismiss", headers=bearer(bob)).status_code == 404


# ---------------------------------------------------------------- access problems & leaving

def test_when_google_refuses_access_the_user_is_told_to_reconnect(client, gmail):
    token = new_user_token()
    connect(client, token)
    with session_scope() as db:  # force a refresh by expiring the stored access token
        a = db.scalars(select(ConnectedAccount).where(ConnectedAccount.provider_email == "me@gmail.test",
                                                     ConnectedAccount.connection_status == ConnectedAccount.ACTIVE)
                       .order_by(ConnectedAccount.created_at.desc())).first()
        a.token_expiry = datetime.now(timezone.utc) - timedelta(seconds=10)
    gmail.reject_access = True
    r = client.post("/api/v1/gmail/sync", headers=bearer(token))
    assert r.status_code == 409 and r.json()["code"] == "GMAIL_RECONNECT_NEEDED"
    assert client.get("/api/v1/gmail/status", headers=bearer(token)).json()["state"] == "EXPIRED"


def test_disconnecting_revokes_at_google_and_deletes_what_we_kept(client, gmail):
    token = new_user_token()
    app = create_app(client, token, "Stripe", "Backend Engineer")
    connect(client, token)
    gmail.add("d1", "Stripe <jobs@stripe.com>", "Interview invitation", "We would like to invite you for an interview. Please share your availability.", later(1))
    sync(client, token)
    assert len(emails(client, token, "all")) == 1

    assert client.delete("/api/v1/gmail", headers=bearer(token)).status_code == 204
    assert gmail.revoked == ["refresh-token-SECRET"]
    assert client.get("/api/v1/gmail/status", headers=bearer(token)).json()["connected"] is False
    assert emails(client, token, "all") == []
    # what the emails already told the application stays on its timeline
    assert application(client, token, app)["status"] == "INTERVIEW"
