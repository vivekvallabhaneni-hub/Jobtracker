package com.jobtracker.enrichment;

import static org.assertj.core.api.Assertions.assertThat;

import org.jsoup.Jsoup;
import org.junit.jupiter.api.Test;

import com.jobtracker.application.Enums.JobType;
import com.jobtracker.company.CompanyService;

class JobPageExtractorTest {

    private final JobPageExtractor extractor = new JobPageExtractor();

    private JobPageExtractor.Extracted run(String html, String url) {
        return extractor.extract(Jsoup.parse(html, url), url);
    }

    @Test
    void readsSchemaOrgJobPosting() {
        var r = run("""
            <html><head><title>whatever</title><script type="application/ld+json">
            {"@context":"https://schema.org","@graph":[{"@type":"WebSite"},{"@type":["JobPosting"],"title":"Backend Engineer",
             "hiringOrganization":{"@type":"Organization","name":"Acme Robotics"},"employmentType":["FULL_TIME"],
             "jobLocation":[{"address":{"addressLocality":"Pune","addressRegion":"MH"}}],"description":"<p>Build <b>APIs</b></p>"}]}
            </script></head><body></body></html>""", "https://jobs.lever.co/acme/123");
        assertThat(r.title()).isEqualTo("Backend Engineer");
        assertThat(r.company()).isEqualTo("Acme Robotics");
        assertThat(r.location()).isEqualTo("Pune, MH");
        assertThat(r.jobType()).isEqualTo(JobType.FULL_TIME);
        assertThat(r.description()).isEqualTo("Build APIs");
    }

    @Test
    void readsExplicitTitlePatterns() {
        var at = run("<title>Data Analyst at Indigo Analytics | Indeed</title>", "https://in.indeed.com/viewjob?jk=1");
        assertThat(at.title()).isEqualTo("Data Analyst");
        assertThat(at.company()).isEqualTo("Indigo Analytics");

        var hiring = run("<title>Fixture Corp hiring Frontend Engineer in Hyderabad | LinkedIn</title>", "https://www.linkedin.com/jobs/view/1");
        assertThat(hiring.company()).isEqualTo("Fixture Corp");
        assertThat(hiring.title()).isEqualTo("Frontend Engineer");
        assertThat(hiring.location()).isEqualTo("Hyderabad");
    }

    @Test
    void companyOwnSiteFallsBackToHeadingAndHostname() {
        var r = run("<html><head><title>Careers</title></head><body><h1>Platform Engineer</h1></body></html>",
            "https://careers.examplecorp.com/jobs/platform-engineer");
        assertThat(r.title()).isEqualTo("Platform Engineer");
        assertThat(r.company()).isEqualTo("Examplecorp");
    }

    @Test
    void doesNotGuessOnSharedBoardsOrWhenNothingIsThere() {
        // a bare job-board page: the heading could be anything, and the host says nothing about the employer
        var board = run("<title>Jobs</title><body><h1>Search results</h1></body>", "https://www.naukri.com/some-page");
        assertThat(board.title()).isNull();
        assertThat(board.company()).isNull();
        assertThat(run("<html><body><p>hi</p></body></html>", "https://www.linkedin.com/jobs/view/9").isEmpty()).isTrue();
    }

    @Test
    void guessesCompanyFromOwnWebsiteOnly() {
        assertThat(CompanyService.guessFromHost("careers.acme.co.in")).isEqualTo("Acme");
        assertThat(CompanyService.guessFromHost("www.zoho.com")).isEqualTo("Zoho");
        assertThat(CompanyService.guessFromHost("jobs.lever.co")).isNull();
        assertThat(CompanyService.guessFromHost("acme.myworkdayjobs.com")).isNull();
        assertThat(CompanyService.guessFromHost("www.linkedin.com")).isNull();
        assertThat(CompanyService.guessFromHost("localhost")).isNull();
    }
}
