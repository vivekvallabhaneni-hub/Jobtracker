"""Port of JobPageExtractorTest.java."""
from app import companies
from app.enrichment.extractor import extract
from app.enrichment.fetcher import parse_html
from app.enums import JobType


def run(html: str, url: str):
    return extract(parse_html(html), url)


def test_reads_schema_org_job_posting():
    r = run("""
        <html><head><title>whatever</title><script type="application/ld+json">
        {"@context":"https://schema.org","@graph":[{"@type":"WebSite"},{"@type":["JobPosting"],"title":"Backend Engineer",
         "hiringOrganization":{"@type":"Organization","name":"Acme Robotics"},"employmentType":["FULL_TIME"],
         "jobLocation":[{"address":{"addressLocality":"Pune","addressRegion":"MH"}}],"description":"<p>Build <b>APIs</b></p>"}]}
        </script></head><body></body></html>""", "https://jobs.lever.co/acme/123")
    assert r.title == "Backend Engineer"
    assert r.company == "Acme Robotics"
    assert r.location == "Pune, MH"
    assert r.job_type == JobType.FULL_TIME
    assert r.description == "Build APIs"


def test_reads_explicit_title_patterns():
    at = run("<title>Data Analyst at Indigo Analytics | Indeed</title>", "https://in.indeed.com/viewjob?jk=1")
    assert at.title == "Data Analyst"
    assert at.company == "Indigo Analytics"

    hiring = run("<title>Fixture Corp hiring Frontend Engineer in Hyderabad | LinkedIn</title>", "https://www.linkedin.com/jobs/view/1")
    assert hiring.company == "Fixture Corp"
    assert hiring.title == "Frontend Engineer"
    assert hiring.location == "Hyderabad"


def test_company_own_site_falls_back_to_heading_and_hostname():
    r = run("<html><head><title>Careers</title></head><body><h1>Platform Engineer</h1></body></html>",
            "https://careers.examplecorp.com/jobs/platform-engineer")
    assert r.title == "Platform Engineer"
    assert r.company == "Examplecorp"


def test_does_not_guess_on_shared_boards_or_when_nothing_is_there():
    # a bare job-board page: the heading could be anything, and the host says nothing about the employer
    board = run("<title>Jobs</title><body><h1>Search results</h1></body>", "https://www.naukri.com/some-page")
    assert board.title is None
    assert board.company is None
    assert run("<html><body><p>hi</p></body></html>", "https://www.linkedin.com/jobs/view/9").is_empty()


def test_guesses_company_from_own_website_only():
    assert companies.guess_from_host("careers.acme.co.in") == "Acme"
    assert companies.guess_from_host("www.zoho.com") == "Zoho"
    assert companies.guess_from_host("jobs.lever.co") is None
    assert companies.guess_from_host("acme.myworkdayjobs.com") is None
    assert companies.guess_from_host("www.linkedin.com") is None
    assert companies.guess_from_host("localhost") is None


# ---- beyond the Java test

def test_description_fallback_site_name_and_remote():
    r = run("""<html><head><meta property="og:site_name" content="Initech Careers">
        <script type="application/ld+json">[{"@type":"JobPosting","jobLocationType":"TELECOMMUTE","employmentType":"Intern"}]</script>
        </head><body><h1>QA Engineer</h1><div id="jobDescriptionText"><p>Test</p><p>things</p></div></body></html>""",
            "https://jobs.initech.com/1")
    assert r.title == "QA Engineer"
    assert r.company == "Initech"
    assert r.location == "Remote"
    assert r.job_type == JobType.INTERNSHIP
    assert r.description == "Testthings"
