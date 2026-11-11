package com.jobtracker.gmail;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;

import com.jayway.jsonpath.JsonPath;
import com.jobtracker.ApiTestSupport;

@Import(FakeGmail.Config.class)
class GmailApiTest extends ApiTestSupport {

    @Autowired FakeGmail gmail;
    @Autowired ConnectedAccountRepository accounts;

    private Instant now;

    private Instant later(int minutes) {
        return now.plusSeconds(60L * minutes);
    }

    @BeforeEach
    void clean() {
        gmail.reset();
        now = Instant.now();
    }

    // ---------------------------------------------------------------- helpers

    private String createApp(String token, String company, String title) throws Exception {
        String json = mvc.perform(post("/api/v1/applications").header("Authorization", bearer(token)).contentType(MediaType.APPLICATION_JSON)
                .content("{\"companyName\":\"%s\",\"jobTitle\":\"%s\",\"platform\":\"NAUKRI\"}".formatted(company, title)))
            .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        return JsonPath.read(json, "$.id");
    }

    private void connect(String token) throws Exception {
        String url = JsonPath.read(mvc.perform(post("/api/v1/gmail/connect").header("Authorization", bearer(token)))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(), "$.url");
        String state = url.substring(url.indexOf("state=") + 6);
        mvc.perform(get("/api/v1/gmail/callback").param("code", "good-code").param("state", state))
            .andExpect(status().isFound())
            .andExpect(header().string("Location", "http://localhost:5173/settings?gmail=connected"));
    }

    private String sync(String token) throws Exception {
        return mvc.perform(post("/api/v1/gmail/sync").header("Authorization", bearer(token))).andExpect(status().isOk())
            .andReturn().getResponse().getContentAsString();
    }

    private String application(String token, String id) throws Exception {
        return mvc.perform(get("/api/v1/applications/" + id).header("Authorization", bearer(token))).andExpect(status().isOk())
            .andReturn().getResponse().getContentAsString();
    }

    // ---------------------------------------------------------------- connecting

    @Test
    void connectingStoresEncryptedTokensAndReportsTheMailbox() throws Exception {
        String token = newUserToken();
        mvc.perform(get("/api/v1/gmail/status").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.configured").value(true)).andExpect(jsonPath("$.connected").value(false));

        connect(token);

        mvc.perform(get("/api/v1/gmail/status").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.connected").value(true)).andExpect(jsonPath("$.email").value("me@gmail.test"))
            .andExpect(jsonPath("$.state").value("ACTIVE"));

        ConnectedAccount stored = accounts.findAll().stream().filter(a -> "me@gmail.test".equals(a.getProviderEmail())).findFirst().orElseThrow();
        assertThat(stored.getRefreshTokenEncrypted()).startsWith("v1:").doesNotContain("SECRET");
        assertThat(stored.getAccessTokenEncrypted()).startsWith("v1:").doesNotContain("AAA");
    }

    @Test
    void aTamperedOrForeignStateIsRefused() throws Exception {
        String token = newUserToken();
        String url = JsonPath.read(mvc.perform(post("/api/v1/gmail/connect").header("Authorization", bearer(token)))
            .andReturn().getResponse().getContentAsString(), "$.url");
        String state = url.substring(url.indexOf("state=") + 6);
        String forged = UUID.randomUUID() + state.substring(state.indexOf('.'));
        mvc.perform(get("/api/v1/gmail/callback").param("code", "good-code").param("state", forged))
            .andExpect(status().isFound()).andExpect(header().string("Location", "http://localhost:5173/settings?gmail=error"));
        mvc.perform(get("/api/v1/gmail/callback").param("error", "access_denied"))
            .andExpect(status().isFound()).andExpect(header().string("Location", "http://localhost:5173/settings?gmail=denied"));
        mvc.perform(get("/api/v1/gmail/status").header("Authorization", bearer(token))).andExpect(jsonPath("$.connected").value(false));
    }

    @Test
    void everythingElseNeedsASignedInUser() throws Exception {
        mvc.perform(get("/api/v1/gmail/status")).andExpect(status().isUnauthorized());
        mvc.perform(post("/api/v1/gmail/sync")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/gmail/emails")).andExpect(status().isUnauthorized());
    }

    @Test
    void syncingWithoutGmailExplainsWhatToDo() throws Exception {
        mvc.perform(post("/api/v1/gmail/sync").header("Authorization", bearer(newUserToken())))
            .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("GMAIL_NOT_CONNECTED"));
    }

    // ---------------------------------------------------------------- reading the inbox

    @Test
    void emailsFromTheCompanyUpdateTheRightApplications() throws Exception {
        String token = newUserToken();
        String happiest = createApp(token, "Happiest Minds Technologies", "Software Engineer");
        String zohoBackend = createApp(token, "Zoho Corporation", "Backend Engineer");
        String zohoQa = createApp(token, "Zoho Corporation", "QA Analyst");
        connect(token);

        gmail.add("m1", "Happiest Minds Careers <careers@happiestminds.com>", "Thank you for applying", "We have received your application for Software Engineer.", later(1));
        gmail.add("m2", "Talent Team <hr@happiestminds.com>", "Interview invitation", "We would like to invite you for a technical interview. Please share your availability.", later(2));
        gmail.add("m3", "Happiest Minds Careers <careers@happiestminds.com>", "Update on your application", "We regret to inform you that we will not be moving forward.", later(3));
        gmail.add("m4", "Zoho Recruitment <recruitment@zoho.com>", "Your application", "We regret to inform you that we are unable to proceed with your application.", later(4));
        gmail.add("m5", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "Your application was viewed", "Congratulations, the recruiter viewed your application. Interview tips inside.", later(5));
        gmail.add("m6", "Power Co <bills@electric.example>", "Your bill is ready", "Amount due 1200", later(6));

        String summary = sync(token);
        assertThat((Integer) JsonPath.read(summary, "$.checked")).isEqualTo(6);
        assertThat((Integer) JsonPath.read(summary, "$.updated")).isEqualTo(3);
        assertThat((Integer) JsonPath.read(summary, "$.needsReview")).isEqualTo(1);
        assertThat((Integer) JsonPath.read(summary, "$.ignored")).isEqualTo(2);

        String detail = application(token, happiest);
        assertThat((String) JsonPath.read(detail, "$.status")).isEqualTo("REJECTED");
        List<String> emailEvents = JsonPath.read(detail, "$.events[?(@.source=='EMAIL')].type");
        assertThat(emailEvents).containsExactly("EMAIL_RECEIVED", "STATUS_CHANGED", "STATUS_CHANGED");
        List<String> emailTexts = JsonPath.read(detail, "$.events[?(@.source=='EMAIL')].description");
        assertThat(emailTexts.get(emailTexts.size() - 1)).contains("Happiest Minds Careers").contains("Update on your application");

        // two Zoho applications and no role in the mail: it asks instead of guessing
        assertThat((String) JsonPath.read(application(token, zohoBackend), "$.status")).isEqualTo("APPLIED");
        assertThat((String) JsonPath.read(application(token, zohoQa), "$.status")).isEqualTo("APPLIED");
        String pending = mvc.perform(get("/api/v1/gmail/emails").header("Authorization", bearer(token)))
            .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1))
            .andExpect(jsonPath("$[0].suggestedStatus").value("REJECTED")).andExpect(jsonPath("$[0].candidates.length()").value(2))
            .andReturn().getResponse().getContentAsString();

        // reading the same inbox again changes nothing
        assertThat((Integer) JsonPath.read(sync(token), "$.checked")).isEqualTo(0);

        // the user picks the QA application
        String emailId = JsonPath.read(pending, "$[0].id");
        mvc.perform(post("/api/v1/gmail/emails/" + emailId + "/confirm").header("Authorization", bearer(token)).contentType(MediaType.APPLICATION_JSON)
                .content("{\"applicationId\":\"" + zohoQa + "\"}"))
            .andExpect(status().isNoContent());
        assertThat((String) JsonPath.read(application(token, zohoQa), "$.status")).isEqualTo("REJECTED");
        assertThat((String) JsonPath.read(application(token, zohoBackend), "$.status")).isEqualTo("APPLIED");
        mvc.perform(get("/api/v1/gmail/emails").header("Authorization", bearer(token))).andExpect(jsonPath("$.length()").value(0));
        mvc.perform(post("/api/v1/gmail/emails/" + emailId + "/confirm").header("Authorization", bearer(token)).contentType(MediaType.APPLICATION_JSON)
                .content("{\"applicationId\":\"" + zohoQa + "\"}"))
            .andExpect(status().isConflict());
    }

    @Test
    void anEmailThatTheRoleIdentifiesIsAppliedWithoutAsking() throws Exception {
        String token = newUserToken();
        createApp(token, "Zoho Corporation", "Backend Engineer");
        String qa = createApp(token, "Zoho Corporation", "QA Analyst");
        connect(token);
        gmail.add("q1", "Zoho Recruitment <recruitment@zoho.com>", "Interview for QA Analyst", "We would like to invite you for an interview for the QA Analyst role.", later(1));

        sync(token);
        assertThat((String) JsonPath.read(application(token, qa), "$.status")).isEqualTo("INTERVIEW");
    }

    @Test
    void aLateArrivingOlderEmailNeverMovesAnApplicationBackwards() throws Exception {
        String token = newUserToken();
        String app = createApp(token, "Stripe", "Backend Engineer");
        connect(token);
        gmail.add("s1", "Stripe Recruiting <recruiting@stripe.com>", "Interview invitation", "We would like to invite you for an interview. Please share your availability.", later(10));
        sync(token);
        assertThat((String) JsonPath.read(application(token, app), "$.status")).isEqualTo("INTERVIEW");

        gmail.add("s0", "Stripe <jobs@stripe.com>", "Thanks for applying", "We have received your application.", later(2));
        sync(token);
        String detail = application(token, app);
        assertThat((String) JsonPath.read(detail, "$.status")).isEqualTo("INTERVIEW");
        assertThat(JsonPath.<List<String>>read(detail, "$.events[?(@.source=='EMAIL')].type")).hasSize(2);
    }

    @Test
    void anUnrelatedCompanysEmailIsOfferedToTheUserNotApplied() throws Exception {
        String token = newUserToken();
        String app = createApp(token, "Razorpay", "Backend Engineer");
        connect(token);
        gmail.add("x1", "Acme HR <hr@acme-industries.com>", "Interview invitation", "We would like to invite you for an interview. Please share your availability.", later(1));

        sync(token);
        assertThat((String) JsonPath.read(application(token, app), "$.status")).isEqualTo("APPLIED");
        String emailId = JsonPath.read(mvc.perform(get("/api/v1/gmail/emails").header("Authorization", bearer(token)))
            .andExpect(jsonPath("$.length()").value(1)).andExpect(jsonPath("$[0].candidates.length()").value(0))
            .andReturn().getResponse().getContentAsString(), "$[0].id");
        mvc.perform(post("/api/v1/gmail/emails/" + emailId + "/dismiss").header("Authorization", bearer(token))).andExpect(status().isNoContent());
        mvc.perform(get("/api/v1/gmail/emails").header("Authorization", bearer(token))).andExpect(jsonPath("$.length()").value(0));
    }

    @Test
    void peopleCannotTouchEachOthersEmails() throws Exception {
        String alice = newUserToken();
        createApp(alice, "Acme Robotics", "Engineer");
        connect(alice);
        gmail.add("a1", "Acme <jobs@acme-robotics-x.com>", "Interview invitation", "We would like to invite you for an interview. Please share your availability.", later(1));
        sync(alice);
        String emailId = JsonPath.read(mvc.perform(get("/api/v1/gmail/emails").header("Authorization", bearer(alice))).andReturn().getResponse().getContentAsString(), "$[0].id");

        String bob = newUserToken();
        String bobApp = createApp(bob, "Acme Robotics", "Engineer");
        mvc.perform(get("/api/v1/gmail/emails").header("Authorization", bearer(bob))).andExpect(jsonPath("$.length()").value(0));
        mvc.perform(post("/api/v1/gmail/emails/" + emailId + "/confirm").header("Authorization", bearer(bob)).contentType(MediaType.APPLICATION_JSON)
                .content("{\"applicationId\":\"" + bobApp + "\"}"))
            .andExpect(status().isNotFound());
        mvc.perform(post("/api/v1/gmail/emails/" + emailId + "/dismiss").header("Authorization", bearer(bob))).andExpect(status().isNotFound());
    }

    // ---------------------------------------------------------------- access problems & leaving

    @Test
    void whenGoogleRefusesAccessTheUserIsToldToReconnect() throws Exception {
        String token = newUserToken();
        connect(token);
        // force a refresh by expiring the stored access token
        ConnectedAccount a = accounts.findAll().stream().filter(x -> "me@gmail.test".equals(x.getProviderEmail()) && ConnectedAccount.ACTIVE.equals(x.getConnectionStatus()))
            .reduce((x, y) -> y).orElseThrow();
        a.setTokenExpiry(Instant.now().minusSeconds(10));
        accounts.save(a);
        gmail.rejectAccess = true;

        mvc.perform(post("/api/v1/gmail/sync").header("Authorization", bearer(token)))
            .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("GMAIL_RECONNECT_NEEDED"));
        mvc.perform(get("/api/v1/gmail/status").header("Authorization", bearer(token))).andExpect(jsonPath("$.state").value("EXPIRED"));
    }

    @Test
    void disconnectingRevokesAtGoogleAndDeletesWhatWeKept() throws Exception {
        String token = newUserToken();
        String app = createApp(token, "Stripe", "Backend Engineer");
        connect(token);
        gmail.add("d1", "Stripe <jobs@stripe.com>", "Interview invitation", "We would like to invite you for an interview. Please share your availability.", later(1));
        sync(token);
        mvc.perform(get("/api/v1/gmail/emails").param("state", "all").header("Authorization", bearer(token))).andExpect(jsonPath("$.length()").value(1));

        mvc.perform(delete("/api/v1/gmail").header("Authorization", bearer(token))).andExpect(status().isNoContent());

        assertThat(gmail.revoked).containsExactly("refresh-token-SECRET");
        mvc.perform(get("/api/v1/gmail/status").header("Authorization", bearer(token))).andExpect(jsonPath("$.connected").value(false));
        mvc.perform(get("/api/v1/gmail/emails").param("state", "all").header("Authorization", bearer(token))).andExpect(jsonPath("$.length()").value(0));
        // what the emails already told the application stays on its timeline
        assertThat((String) JsonPath.read(application(token, app), "$.status")).isEqualTo("INTERVIEW");
    }
}
