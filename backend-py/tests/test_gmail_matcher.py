"""Port of ApplicationMatcherTest.java."""
import uuid
from datetime import datetime, timedelta, timezone

from app.gmail import matcher, senders
from app.gmail.matcher import Candidate, Email, Outcome, decide

APPLIED = datetime(2026, 5, 1, 10, tzinfo=timezone.utc)
GOT = datetime(2026, 5, 10, 10, tzinfo=timezone.utc)


def app(company, title):
    return Candidate(uuid.uuid4(), company, title, None, APPLIED, False, False)


def mail(sender, subject, body):
    return Email(senders.parse(sender), subject, body, GOT)


def test_company_is_read_from_the_senders_own_domain():
    happiest = app("Happiest Minds Technologies", "Software Engineer")
    d = decide(mail("Talent Team <careers@happiestminds.com>", "Update on your application", "We regret to inform you."), [happiest])
    assert d.outcome == Outcome.AUTO
    assert d.best.application_id == happiest.id
    assert d.best.company >= 0.9


def test_subdomains_and_country_domains_still_identify_the_company():
    c = app("Happiest Minds Technologies Pvt Ltd", "Software Engineer")
    assert decide(mail("hr@mail.happiestminds.co.in", "Hello", "Update"), [c]).outcome == Outcome.AUTO


def test_initials_of_the_company_match_its_domain():
    tcs = app("Tata Consultancy Services", "Systems Engineer")
    assert decide(mail("careers@tcs.com", "Application update", "We will not be moving forward."), [tcs]).outcome == Outcome.AUTO


def test_another_companys_mail_matches_nothing():
    assert decide(mail("careers@infosys.com", "Update", "Thanks"), [app("Happiest Minds Technologies", "Software Engineer")]).outcome == Outcome.NONE


def test_a_look_alike_domain_does_not_count_as_the_company():
    d = decide(mail("careers@happiestminds.evil-site.com", "Update", "Thanks"), [app("Happiest Minds Technologies", "Software Engineer")])
    assert d.outcome == Outcome.NONE


def test_two_applications_at_one_company_and_no_role_in_the_email_needs_the_users_help():
    backend, qa = app("Zoho Corporation", "Backend Engineer"), app("Zoho Corporation", "QA Analyst")
    d = decide(mail("recruitment@zoho.com", "Your application", "We regret to inform you."), [backend, qa])
    assert d.outcome == Outcome.REVIEW
    assert len(d.ranked) == 2


def test_the_role_named_in_the_email_picks_between_applications_at_one_company():
    backend, qa = app("Zoho Corporation", "Backend Engineer"), app("Zoho Corporation", "QA Analyst")
    d = decide(mail("recruitment@zoho.com", "Your application for QA Analyst", "We would like to invite you for an interview."), [backend, qa])
    assert d.outcome == Outcome.AUTO
    assert d.best.application_id == qa.id


def test_a_hiring_platform_sender_takes_the_company_from_its_display_name():
    stripe = app("Stripe", "Backend Engineer")
    d = decide(mail("Stripe Recruiting <no-reply@greenhouse.io>", "Thanks for applying", "Your application to Stripe was received."), [stripe])
    assert d.outcome == Outcome.AUTO
    assert decide(mail("no-reply@greenhouse.io", "Hello", "Nothing here"), [stripe]).outcome == Outcome.NONE


def test_a_recruiters_personal_mailbox_only_gets_a_suggestion():
    zoho = app("Zoho Corporation", "Backend Engineer")
    d = decide(mail("Priya <priya.recruits@gmail.com>", "Interview", "I am recruiting for Zoho Corporation and would like to schedule an interview."), [zoho])
    assert d.outcome == Outcome.REVIEW


def test_the_job_id_in_the_email_settles_it():
    c = Candidate(uuid.uuid4(), "Acme Robotics", "Role not detected", "R-2026-14432", APPLIED, False, True)
    d = decide(mail("noreply@somevendor.io", "Application R-2026-14432", "Update on requisition R-2026-14432"), [c])
    assert d.outcome == Outcome.AUTO


def test_an_email_from_before_the_application_is_not_automatically_linked():
    c = Candidate(uuid.uuid4(), "Happiest Minds Technologies", "Software Engineer", None, GOT + timedelta(days=5), False, False)
    assert decide(mail("careers@happiestminds.com", "Update", "We regret to inform you."), [c]).outcome != Outcome.AUTO


def test_generic_words_match_whatever_their_order():
    assert matcher.only_generic("technologies")
    assert matcher.only_generic("technologiesindia")
    assert matcher.only_generic("techhr")
    assert not matcher.only_generic("technologiesx")
    assert not matcher.only_generic("evil")


def test_senders_are_parsed():
    s = senders.parse('"Careers, Acme" <Jobs@Mail.Acme.co.in>')
    assert s.name == "Careers, Acme"
    assert s.address == "jobs@mail.acme.co.in"
    assert senders.company_label(s.domain) == "acme"
    assert senders.parse("plain@acme.com").domain == "acme.com"
    assert senders.is_job_board("jobalerts.linkedin.com")
    assert not senders.is_job_board("acme.com")
    assert senders.is_third_party("boards.greenhouse.io")
    assert not senders.is_third_party("zoho.com")
