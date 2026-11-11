package com.jobtracker.enrichment;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import org.jsoup.Jsoup;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.ResultActions;

import com.jayway.jsonpath.JsonPath;
import com.jobtracker.ApiTestSupport;

@TestPropertySource(properties = "app.enrichment.async=false")
@Import(EnrichmentApiTest.StubFetcherConfig.class)
class EnrichmentApiTest extends ApiTestSupport {

    /** Serves canned pages instead of touching the network. A null/absent entry simulates a login wall (HTTP 999). */
    @TestConfiguration
    static class StubFetcherConfig {
        static final Map<String, String> PAGES = new ConcurrentHashMap<>();

        @Bean
        @Primary
        PageFetcher stubFetcher() {
            return url -> {
                String html = PAGES.get(url);
                if (html == null) return new PageFetcher.FetchedPage(url, 999, null);
                return new PageFetcher.FetchedPage(url, 200, Jsoup.parse(html, url));
            };
        }
    }

    private ResultActions create(String token, String json) throws Exception {
        return mvc.perform(post("/api/v1/applications").header("Authorization", bearer(token))
            .contentType(MediaType.APPLICATION_JSON).content(json));
    }

    private String idOf(ResultActions created) throws Exception {
        return JsonPath.read(created.andReturn().getResponse().getContentAsString(), "$.id");
    }

    @Test
    void linkOnlyApplicationIsFilledInFromTheJobPage() throws Exception {
        StubFetcherConfig.PAGES.put("https://careers.initech.example/jobs/42", """
            <html><head><script type="application/ld+json">{"@type":"JobPosting","title":"Site Reliability Engineer",
              "hiringOrganization":{"name":"Initech"},"employmentType":"FULL_TIME",
              "jobLocation":{"address":{"addressLocality":"Mumbai"}}}</script></head><body></body></html>""");
        String token = newUserToken();

        // no company, no title: only the link
        String id = idOf(create(token, """
            {"platform":"CAREER_PAGE","jobUrl":"https://careers.initech.example/jobs/42","captureSource":"EXTENSION_AUTO"}""")
            .andExpect(status().isCreated()));

        // enrichment ran right after the save
        mvc.perform(get("/api/v1/applications/" + id).header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.companyName").value("Initech"))
            .andExpect(jsonPath("$.jobTitle").value("Site Reliability Engineer"))
            .andExpect(jsonPath("$.location").value("Mumbai"))
            .andExpect(jsonPath("$.needsCompany").value(false))
            .andExpect(jsonPath("$.needsTitle").value(false))
            .andExpect(jsonPath("$.events[?(@.type=='DETAILS_UPDATED')].source").value("SYSTEM"));
    }

    @Test
    void unreadablePagesStayFlaggedUntilTheUserFillsThemIn() throws Exception {
        // not in the stub's pages -> behaves like a login wall
        String token = newUserToken();
        String id = idOf(create(token, """
            {"platform":"LINKEDIN","jobUrl":"https://www.linkedin.com/jobs/view/555/","externalJobId":"555"}""")
            .andExpect(status().isCreated())
            .andExpect(jsonPath("$.jobTitle").value("Role not detected"))
            .andExpect(jsonPath("$.companyName").value("Unknown company")));

        mvc.perform(get("/api/v1/applications").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.items[0].needsDetails").value(true));
        mvc.perform(get("/api/v1/applications/summary").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.stats.needsDetails").value(1));

        mvc.perform(post("/api/v1/applications/" + id + "/enrich").header("Authorization", bearer(token)))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.outcome").value("LOGIN_REQUIRED"))
            .andExpect(jsonPath("$.application.needsTitle").value(true));

        // the user fills in only the role: company is still flagged
        mvc.perform(patch("/api/v1/applications/" + id).header("Authorization", bearer(token))
                .contentType(MediaType.APPLICATION_JSON).content("{\"jobTitle\":\"SDE II\"}"))
            .andExpect(jsonPath("$.needsTitle").value(false))
            .andExpect(jsonPath("$.needsCompany").value(true));
        mvc.perform(patch("/api/v1/applications/" + id).header("Authorization", bearer(token))
                .contentType(MediaType.APPLICATION_JSON).content("{\"companyName\":\"Fixture Corp\"}"))
            .andExpect(jsonPath("$.needsCompany").value(false));
        mvc.perform(get("/api/v1/applications/summary").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.stats.needsDetails").value(0));
    }

    @Test
    void companyIsGuessedFromOwnWebsiteAndWithoutALinkDetailsAreRequired() throws Exception {
        String token = newUserToken();
        create(token, """
            {"platform":"CAREER_PAGE","jobUrl":"https://careers.globex.example/apply/9"}""")
            .andExpect(status().isCreated())
            .andExpect(jsonPath("$.companyName").value("Globex"))
            .andExpect(jsonPath("$.needsCompany").value(true)); // guessed, not confirmed

        create(token, """
            {"platform":"CAREER_PAGE","companyName":"Acme"}""")
            .andExpect(status().isBadRequest())
            .andExpect(jsonPath("$.code").value("DETAILS_REQUIRED"));
    }

    @Test
    void enrichIsScopedToTheOwner() throws Exception {
        String owner = newUserToken();
        String other = newUserToken();
        String id = idOf(create(owner, """
            {"platform":"OTHER","jobUrl":"https://example.com/jobs/1"}""").andExpect(status().isCreated()));
        mvc.perform(post("/api/v1/applications/" + id + "/enrich").header("Authorization", bearer(other)))
            .andExpect(status().isNotFound());
    }
}
