"""Port of GmailCreatesApplicationsTest.java. Website-only tracking: "your application was received" emails create the
applications, no extension needed; unclear ones wait on the Emails page and can be created there."""
from datetime import datetime, timedelta, timezone

from tests.conftest import bearer, new_user_token
from tests.gmail_helpers import apps, connect, create_app, emails, gmail, sync  # noqa: F401  (gmail is a fixture)

NOW = datetime.now(timezone.utc)
LINKEDIN = "LinkedIn <jobs-noreply@linkedin.com>"


def ago(hours: int) -> datetime:
    return NOW - timedelta(hours=hours)


def app_of(all_apps, company):
    found = [a for a in all_apps if a["companyName"] == company]
    assert found, f"no application for {company} in {all_apps}"
    return found[0]


def at(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def linkedin_body(company, title):
    return (f"Your application was sent to {company}\n\n{title}\n{company} · Bengaluru, Karnataka, India (Hybrid)\n"
            "Applied on December 20, 2026\n\nTop jobs for you\nBackend Engineer\nSwiggy · Bengaluru")


def test_confirmations_become_applications_and_alerts_do_not(client, gmail):
    token = new_user_token()
    connect(client, token)
    gmail.add("c1", LINKEDIN, "Alex, your application was sent to Razorpay", linkedin_body("Razorpay", "Software Development Engineer II"), ago(50))
    gmail.add("c2", "Indeed Apply <indeedapply@indeed.com>", "Indeed Application: Java Developer",
              "Application submitted\n\nJava Developer\nInfosys - Hyderabad, Telangana\n\nThe following items were sent to Infosys.", ago(40))
    gmail.add("c3", "Naukri <info@naukri.com>", "Application sent successfully",
              "You have successfully applied for the Full Stack Developer position at Tata Consultancy Services.", ago(30))
    gmail.add("c4", "Freshworks Hiring Team <no-reply@us.greenhouse-mail.io>", "Thank you for applying to Freshworks",
              "Thanks for applying for the Senior Backend Engineer role at Freshworks. We are reviewing your application.", ago(20))
    # noise from the same boards
    gmail.add("n1", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "30+ new jobs for you", "Jobs matching Java Developer. Apply now.", ago(10))
    gmail.add("n2", LINKEDIN, "Your application was viewed by Razorpay", "A recruiter viewed your application. Interview tips inside.", ago(9))
    gmail.add("n3", "Naukri <info@naukri.com>", "Recruiters are looking at your profile", "Your profile was viewed 12 times. Recommended jobs inside.", ago(8))

    summary = sync(client, token)
    assert summary["created"] == 4 and summary["ignored"] == 3

    all_apps = apps(client, token)
    assert len(all_apps) == 4
    razorpay = app_of(all_apps, "Razorpay")
    assert razorpay["jobTitle"] == "Software Development Engineer II"
    assert (razorpay["platform"], razorpay["status"], razorpay["captureSource"]) == ("LINKEDIN", "APPLIED", "EMAIL")
    assert abs((at(razorpay["applicationDate"]) - ago(50)).total_seconds()) < 1
    assert app_of(all_apps, "Infosys")["platform"] == "INDEED"
    assert app_of(all_apps, "Tata Consultancy Services")["platform"] == "NAUKRI"
    assert app_of(all_apps, "Freshworks")["platform"] == "CAREER_PAGE"
    assert app_of(all_apps, "Freshworks")["jobTitle"] == "Senior Backend Engineer"

    # the timeline says where it came from
    detail = client.get(f"/api/v1/applications/{razorpay['id']}", headers=bearer(token)).text
    assert "Application found in your Gmail" in detail


def test_later_replies_update_the_application_the_email_created(client, gmail):
    token = new_user_token()
    connect(client, token)
    gmail.add("c1", "careers@zoho.com", "Application received",
              "Thank you for your interest in Zoho. We have received your application for the QA Analyst position.", ago(48))
    gmail.add("c2", "Zoho Recruitment <recruitment@zoho.com>", "Interview invitation - QA Analyst",
              "We would like to invite you for a technical interview for the QA Analyst role. Please share your availability.", ago(2))
    summary = sync(client, token)
    assert summary["created"] == 1 and summary["updated"] == 1
    all_apps = apps(client, token)
    assert len(all_apps) == 1
    assert all_apps[0]["companyName"].startswith("Zoho")  # companies are shared: "Zoho Corporation" may exist already
    assert all_apps[0]["status"] == "INTERVIEW"
    assert all_apps[0]["sourceSite"] == "zoho.com"


def test_an_application_the_extension_already_saved_is_not_duplicated(client, gmail):
    token = new_user_token()
    create_app(client, token, "Razorpay", "Software Development Engineer II", platform="LINKEDIN", captureSource="EXTENSION_AUTO")
    connect(client, token)
    gmail.add("c1", LINKEDIN, "Your application was sent to Razorpay", linkedin_body("Razorpay", "Software Development Engineer II"), NOW + timedelta(seconds=60))
    # the same job, confirmed again by the company itself
    gmail.add("c2", "Razorpay Careers <careers@razorpay.com>", "Thank you for applying to Razorpay",
              "We have received your application for Software Development Engineer II.", NOW + timedelta(seconds=120))
    assert sync(client, token)["created"] == 0
    assert len(apps(client, token)) == 1


def test_a_second_role_at_the_same_company_is_its_own_application(client, gmail):
    token = new_user_token()
    connect(client, token)
    gmail.add("c1", LINKEDIN, "Your application was sent to Swiggy", linkedin_body("Swiggy", "Backend Engineer"), ago(30))
    gmail.add("c2", LINKEDIN, "Your application was sent to Swiggy", linkedin_body("Swiggy", "Data Analyst"), ago(20))
    # a repeat of the first one (LinkedIn and the company both confirm)
    gmail.add("c3", "Swiggy Hiring Team <no-reply@hire.lever.co>", "Thanks for applying to Swiggy",
              "Thank you for applying for the Backend Engineer role at Swiggy.", ago(19))
    sync(client, token)
    assert sorted(a["jobTitle"] for a in apps(client, token)) == ["Backend Engineer", "Data Analyst"]


def test_syncing_again_does_not_create_the_same_application_twice(client, gmail):
    token = new_user_token()
    connect(client, token)
    gmail.add("c1", LINKEDIN, "Your application was sent to Razorpay", linkedin_body("Razorpay", "SDE II"), ago(5))
    sync(client, token)
    sync(client, token)
    assert len(apps(client, token)) == 1


def test_an_unknown_role_is_flagged_for_the_user_to_fill_in(client, gmail):
    token = new_user_token()
    connect(client, token)
    gmail.add("c1", "Postman Recruiting <no-reply@hire.lever.co>", "We've received your application",
              "Hi there, we have received your application and will be in touch.", ago(5))
    sync(client, token)
    assert app_of(apps(client, token), "Postman")["needsDetails"] is True


# ---------------------------------------------------------------- "create from this email" on the Emails page

def create_from(client, token, email_id, body):
    return client.post(f"/api/v1/gmail/emails/{email_id}/create", headers=bearer(token), json=body)


def test_a_confirmation_without_a_company_waits_on_the_emails_page_and_can_be_created_there(client, gmail):
    token = new_user_token()
    connect(client, token)
    gmail.add("u1", "Naukri <info@naukri.com>", "Thank you for applying", "We have received your application. All the best!", ago(3))
    summary = sync(client, token)
    assert summary["created"] == 0 and summary["needsReview"] == 1
    assert apps(client, token) == []

    waiting = emails(client, token)
    assert len(waiting) == 1
    assert waiting[0]["suggestion"]["platform"] == "NAUKRI"
    assert waiting[0]["suggestion"]["companyName"] is None
    assert "company couldn't be read" in waiting[0]["reason"]

    r = create_from(client, token, waiting[0]["id"], {"companyName": "Wipro", "jobTitle": "Java Developer", "platform": "NAUKRI"})
    assert r.status_code == 201
    all_apps = apps(client, token)
    assert len(all_apps) == 1
    a = all_apps[0]
    assert (a["companyName"], a["jobTitle"], a["platform"], a["status"], a["captureSource"]) == ("Wipro", "Java Developer", "NAUKRI", "APPLIED", "EMAIL")
    assert abs((at(a["applicationDate"]) - ago(3)).total_seconds()) < 1
    assert emails(client, token) == []
    # it can only be done once
    assert create_from(client, token, waiting[0]["id"], {"companyName": "Wipro", "platform": "NAUKRI"}).status_code == 409


def test_an_interview_for_a_job_that_was_never_tracked_starts_at_interview(client, gmail):
    token = new_user_token()
    connect(client, token)
    gmail.add("i1", "Talent Team <hr@meesho.com>", "Interview invitation",
              "We would like to invite you for a technical interview. Please share your availability.", ago(2))
    sync(client, token)
    waiting = emails(client, token)
    assert len(waiting) == 1 and waiting[0]["suggestion"]["platform"] == "CAREER_PAGE"
    assert create_from(client, token, waiting[0]["id"], {"companyName": "Meesho", "platform": "CAREER_PAGE"}).status_code == 201
    meesho = app_of(apps(client, token), "Meesho")
    assert meesho["status"] == "INTERVIEW"
    assert meesho["sourceSite"] == "meesho.com"
    assert meesho["needsDetails"] is True  # no role given


def test_creating_needs_a_company_and_only_works_on_your_own_emails(client, gmail):
    token = new_user_token()
    connect(client, token)
    gmail.add("u1", "Naukri <info@naukri.com>", "Thank you for applying", "We have received your application.", ago(3))
    sync(client, token)
    email_id = emails(client, token)[0]["id"]
    assert create_from(client, token, email_id, {"companyName": " ", "platform": "NAUKRI"}).status_code == 400
    assert create_from(client, token, email_id, {"companyName": "Wipro"}).status_code == 400
    assert create_from(client, new_user_token(), email_id, {"companyName": "Wipro", "platform": "NAUKRI"}).status_code == 404
    assert apps(client, token) == []
