"""Port of ConfirmationParserTest.java."""
from app.enums import Platform
from app.gmail import confirmation_parser as cp, senders
from app.gmail.classifier import Kind, classify


def parse(sender, subject, body):
    return cp.parse(senders.parse(sender), subject, body)


def ok(sender, subject, body):
    p = parse(sender, subject, body)
    assert p is not None, f"parsed: {subject}"
    assert classify(subject, body).kind == Kind.CONFIRMATION, f"classified as a confirmation: {subject}"
    return p


def test_linkedin_easy_apply():
    p = ok("LinkedIn <jobs-noreply@linkedin.com>", "Alex, your application was sent to Razorpay",
           "Your application was sent to Razorpay\n\nSoftware Development Engineer II\nRazorpay · Bengaluru, Karnataka, India (On-site)\n"
           "Applied on December 20, 2026\n\nView job\n\nTop jobs for you\nBackend Engineer\nSwiggy · Bengaluru")
    assert (p.company, p.title, p.platform, p.source_site) == ("Razorpay", "Software Development Engineer II", Platform.LINKEDIN, None)


def test_indeed_apply():
    p = ok("Indeed Apply <indeedapply@indeed.com>", "Indeed Application: Java Developer",
           "Application submitted\n\nJava Developer\nInfosys - Hyderabad, Telangana\n\nThe following items were sent to Infosys. Good luck!")
    assert (p.company, p.title, p.platform) == ("Infosys", "Java Developer", Platform.INDEED)


def test_naukri():
    p = ok("Naukri <info@naukri.com>", "Application sent successfully",
           "Hi Alex, you have successfully applied for the Full Stack Developer position at Tata Consultancy Services. All the best!")
    assert (p.company, p.title, p.platform) == ("Tata Consultancy Services", "Full Stack Developer", Platform.NAUKRI)


def test_greenhouse_sent_for_the_employer():
    p = ok("Freshworks Hiring Team <no-reply@us.greenhouse-mail.io>", "Thank you for applying to Freshworks",
           "Hi Alex, thanks for applying for the Senior Backend Engineer role at Freshworks. Our team is reviewing your application.")
    assert (p.company, p.title, p.platform, p.source_site) == ("Freshworks", "Senior Backend Engineer", Platform.CAREER_PAGE, None)


def test_lever_with_only_the_sender_name():
    p = ok("Postman Recruiting <no-reply@hire.lever.co>", "We've received your application", "Hi there, we have received your application and will be in touch.")
    assert p.company == "Postman" and p.title is None


def test_the_companys_own_domain():
    p = ok("careers@zoho.com", "Application received", "Thank you for your interest in Zoho. We have received your application for the QA Analyst position.")
    assert (p.company, p.title, p.platform, p.source_site) == ("Zoho", "QA Analyst", Platform.CAREER_PAGE, "zoho.com")


def test_own_domain_with_no_name_in_the_text_falls_back_to_the_domain():
    assert ok("no-reply@careers.happiestminds.com", "Thank you for applying", "We have received your application.").company == "Happiestminds"


def test_a_job_board_email_that_names_no_company_is_not_parsed():
    assert parse("LinkedIn <jobs-noreply@linkedin.com>", "Your application was viewed", "A recruiter viewed your application.") is None
    assert parse("Naukri <info@naukri.com>", "Thank you for applying", "We have received your application.") is None


def test_free_mail_with_a_generic_name_is_not_parsed():
    assert parse("Careers <someone@gmail.com>", "Thank you for applying", "We have received your application.") is None


def test_placeholder_words_are_never_a_company():
    assert cp.clean_name("our team") is None
    assert cp.clean_name("the position") is None
    assert cp.clean_name("Acme.") == "Acme"
    assert cp.clean_title("a Data Analyst role") == "Data Analyst"
