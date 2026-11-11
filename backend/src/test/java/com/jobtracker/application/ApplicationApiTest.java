package com.jobtracker.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.ResultActions;

import com.jayway.jsonpath.JsonPath;
import com.jobtracker.ApiTestSupport;

class ApplicationApiTest extends ApiTestSupport {

    private ResultActions create(String token, String json) throws Exception {
        return mvc.perform(post("/api/v1/applications").header("Authorization", bearer(token))
            .contentType(MediaType.APPLICATION_JSON).content(json));
    }

    private String createId(String token, String json) throws Exception {
        return JsonPath.read(create(token, json).andExpect(status().isCreated()).andReturn().getResponse().getContentAsString(), "$.id");
    }

    @Test
    void createListAndGetWithTimeline() throws Exception {
        String token = newUserToken();
        String id = createId(token, """
            {"companyName":"Google LLC","jobTitle":"Software Development Engineer","platform":"LINKEDIN",
             "jobUrl":"https://www.linkedin.com/jobs/view/4087231956/?trk=abc&utm_source=x","externalJobId":"4087231956",
             "location":"Bengaluru","jobType":"FULL_TIME","captureSource":"EXTENSION_AUTO"}""");

        mvc.perform(get("/api/v1/applications/" + id).header("Authorization", bearer(token)))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.companyName").value("Google LLC"))
            .andExpect(jsonPath("$.status").value("APPLIED"))
            .andExpect(jsonPath("$.jobUrl").value("https://www.linkedin.com/jobs/view/4087231956"))
            .andExpect(jsonPath("$.events.length()").value(1))
            .andExpect(jsonPath("$.events[0].source").value("EXTENSION"));

        mvc.perform(get("/api/v1/applications").header("Authorization", bearer(token)))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.totalItems").value(1))
            .andExpect(jsonPath("$.items[0].latestEvent.description").value("Application submitted on LinkedIn (captured automatically)"));
    }

    @Test
    void usersCannotSeeEachOthersApplications() throws Exception {
        String alice = newUserToken();
        String bob = newUserToken();
        String id = createId(alice, """
            {"companyName":"Zoho","jobTitle":"MTS","platform":"CAREER_PAGE"}""");

        mvc.perform(get("/api/v1/applications/" + id).header("Authorization", bearer(bob))).andExpect(status().isNotFound());
        mvc.perform(delete("/api/v1/applications/" + id).header("Authorization", bearer(bob))).andExpect(status().isNotFound());
        mvc.perform(get("/api/v1/applications").header("Authorization", bearer(bob)))
            .andExpect(jsonPath("$.totalItems").value(0));
    }

    @Test
    void duplicatesAreDetectedAndSavedJobsArePromoted() throws Exception {
        String token = newUserToken();
        String json = """
            {"companyName":"Razorpay","jobTitle":"Backend Engineer","platform":"NAUKRI","externalJobId":"N-123"}""";
        String id = createId(token, json);

        create(token, json)
            .andExpect(status().isConflict())
            .andExpect(jsonPath("$.code").value("DUPLICATE_APPLICATION"))
            .andExpect(jsonPath("$.existingApplicationId").value(id))
            .andExpect(jsonPath("$.matchedBy").value("EXTERNAL_JOB_ID"));

        mvc.perform(get("/api/v1/applications/lookup").header("Authorization", bearer(token))
                .param("platform", "naukri").param("externalJobId", "N-123"))
            .andExpect(jsonPath("$.match.id").value(id));

        // explicit re-application is allowed
        mvc.perform(post("/api/v1/applications").param("allowDuplicate", "true").header("Authorization", bearer(token))
                .contentType(MediaType.APPLICATION_JSON).content(json))
            .andExpect(status().isCreated());

        // saved first, then submitted -> the same record is promoted, no duplicate
        String savedId = createId(token, """
            {"companyName":"Swiggy","jobTitle":"SDE I","platform":"INSTAHYRE","jobUrl":"https://www.instahyre.com/job-1","status":"SAVED"}""");
        String promoted = create(token, """
            {"companyName":"Swiggy","jobTitle":"SDE I","platform":"INSTAHYRE","jobUrl":"https://www.instahyre.com/job-1#apply","captureSource":"EXTENSION_AUTO"}""")
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.status").value("APPLIED"))
            .andExpect(jsonPath("$.events.length()").value(2))
            .andReturn().getResponse().getContentAsString();
        assertThat((String) JsonPath.read(promoted, "$.id")).isEqualTo(savedId);
    }

    @Test
    void statusChangesFeedTimelineViewsAndStats() throws Exception {
        String token = newUserToken();
        String a = createId(token, """
            {"companyName":"PhonePe","jobTitle":"Java Developer","platform":"INDEED"}""");
        createId(token, """
            {"companyName":"CRED","jobTitle":"SWE Intern","platform":"CUTSHORT","jobType":"INTERNSHIP"}""");

        mvc.perform(patch("/api/v1/applications/" + a + "/status").header("Authorization", bearer(token))
                .contentType(MediaType.APPLICATION_JSON).content("{\"status\":\"INTERVIEW\",\"note\":\"Round 1 booked\"}"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.status").value("INTERVIEW"))
            .andExpect(jsonPath("$.events[1].fromStatus").value("APPLIED"))
            .andExpect(jsonPath("$.events[1].toStatus").value("INTERVIEW"))
            .andExpect(jsonPath("$.events[1].source").value("USER"));

        mvc.perform(get("/api/v1/applications").param("view", "interview").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.totalItems").value(1));
        mvc.perform(get("/api/v1/applications").param("q", "cre").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.items[0].companyName").value("CRED"));

        mvc.perform(get("/api/v1/applications/summary").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.views.all").value(2))
            .andExpect(jsonPath("$.views.interview").value(1))
            .andExpect(jsonPath("$.stats.total").value(2))
            .andExpect(jsonPath("$.stats.interviewRatePercent").value(50))
            .andExpect(jsonPath("$.stats.awaitingResponse").value(1));

        mvc.perform(post("/api/v1/applications/" + a + "/archive").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.archived").value(true));
        mvc.perform(get("/api/v1/applications/summary").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.views.all").value(1))
            .andExpect(jsonPath("$.views.archived").value(1));

        mvc.perform(delete("/api/v1/applications/" + a).header("Authorization", bearer(token))).andExpect(status().isNoContent());
        mvc.perform(get("/api/v1/applications/" + a).header("Authorization", bearer(token))).andExpect(status().isNotFound());
    }

    @Test
    void everyPlatformIsTrackedBySite() throws Exception {
        String token = newUserToken();
        // any company career site: the site is derived from the job URL
        create(token, """
            {"companyName":"Acme","jobTitle":"Data Engineer","platform":"CAREER_PAGE",
             "jobUrl":"https://WWW.Careers.Acme.com/jobs/42?utm_source=x","captureSource":"EXTENSION_AUTO"}""")
            .andExpect(status().isCreated())
            .andExpect(jsonPath("$.sourceSite").value("careers.acme.com"))
            .andExpect(jsonPath("$.events[0].description").value("Application submitted on careers.acme.com (captured automatically)"));

        // newly named boards
        create(token, """
            {"companyName":"Unacademy","jobTitle":"SDE Intern","platform":"INTERNSHALA","sourceSite":"internshala.com"}""")
            .andExpect(status().isCreated())
            .andExpect(jsonPath("$.platform").value("INTERNSHALA"))
            .andExpect(jsonPath("$.sourceSite").value("internshala.com"));

        mvc.perform(get("/api/v1/applications").param("platform", "internshala").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.totalItems").value(1))
            .andExpect(jsonPath("$.items[0].sourceSite").value("internshala.com"));
    }

    @Test
    void onlyWebLinksCanBeStoredAsJobUrls() throws Exception {
        String token = newUserToken();
        // "javascript:" / "data:" links would run code when the dashboard renders them as clickable links
        for (String bad : new String[] {"javascript:alert(document.cookie)", "data:text/html,<script>1</script>", "file:///etc/passwd", "//evil.example/x", "not a url"}) {
            create(token, "{\"companyName\":\"X\",\"jobTitle\":\"Y\",\"platform\":\"OTHER\",\"jobUrl\":\"" + bad.replace("\"", "\\\"") + "\"}")
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_URL"));
        }
        String id = createId(token, """
            {"companyName":"X","jobTitle":"Y","platform":"OTHER","jobUrl":"https://example.com/jobs/1"}""");
        mvc.perform(patch("/api/v1/applications/" + id).header("Authorization", bearer(token))
                .contentType(MediaType.APPLICATION_JSON).content("{\"jobUrl\":\"javascript:alert(1)\"}"))
            .andExpect(status().isBadRequest())
            .andExpect(jsonPath("$.code").value("INVALID_URL"));
        // a lookup with a junk link is just "no match", not an error
        mvc.perform(get("/api/v1/applications/lookup").param("jobUrl", "javascript:alert(1)").header("Authorization", bearer(token)))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.match").doesNotExist());
    }

    @Test
    void manualEventsAndEdits() throws Exception {
        String token = newUserToken();
        String id = createId(token, """
            {"companyName":"Atlassian","jobTitle":"SE Graduate","platform":"CAREER_PAGE"}""");

        mvc.perform(post("/api/v1/applications/" + id + "/events").header("Authorization", bearer(token))
                .contentType(MediaType.APPLICATION_JSON).content("{\"description\":\"Assessment completed\"}"))
            .andExpect(status().isCreated())
            .andExpect(jsonPath("$.events[1].type").value("NOTE"));

        mvc.perform(patch("/api/v1/applications/" + id).header("Authorization", bearer(token))
                .contentType(MediaType.APPLICATION_JSON).content("{\"notes\":\"Referred by Priya\",\"location\":\"Remote\"}"))
            .andExpect(jsonPath("$.notes").value("Referred by Priya"))
            .andExpect(jsonPath("$.location").value("Remote"))
            .andExpect(jsonPath("$.jobTitle").value("SE Graduate"));
    }

    @Test
    void twoSimultaneousSavesOfTheSameJobGiveOneRecordAndAProperDuplicateAnswer() throws Exception {
        String token = newUserToken();
        String json = "{\"companyName\":\"Acme Robotics\",\"jobTitle\":\"Backend Engineer\",\"platform\":\"LINKEDIN\",\"externalJobId\":\"4400110022\"}";
        ExecutorService pool = Executors.newFixedThreadPool(4);
        try {
            List<Callable<String>> calls = java.util.stream.IntStream.range(0, 4).<Callable<String>>mapToObj(i -> () -> {
                var res = create(token, json).andReturn().getResponse();
                return res.getStatus() + ":" + (res.getStatus() == 409 ? JsonPath.<String>read(res.getContentAsString(), "$.code") : "");
            }).toList();
            java.util.ArrayList<String> outcomes = new java.util.ArrayList<>();
            for (Future<String> f : pool.invokeAll(calls)) outcomes.add(f.get());
            assertThat(outcomes.stream().filter(o -> o.startsWith("201")).count()).as(outcomes.toString()).isEqualTo(1);
            assertThat(outcomes.stream().filter(o -> !o.startsWith("201"))).as(outcomes.toString()).allMatch(o -> o.equals("409:DUPLICATE_APPLICATION"));
        } finally {
            pool.shutdownNow();
        }
        mvc.perform(get("/api/v1/applications").header("Authorization", bearer(token))).andExpect(jsonPath("$.totalItems").value(1));
    }
}
