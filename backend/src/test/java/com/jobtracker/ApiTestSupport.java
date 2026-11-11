package com.jobtracker;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.UUID;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import com.jayway.jsonpath.JsonPath;
import com.jobtracker.mail.Mailer;

/**
 * Boots the whole app against a throwaway PostgreSQL container with emails captured in memory.
 * Rate limits are off here so tests can create many accounts from one address; RateLimitApiTest turns them on.
 */
@SpringBootTest(properties = {"app.security.rate-limits.enabled=false", "app.gmail.scheduler-enabled=false"})
@AutoConfigureMockMvc
@Import({TestcontainersConfiguration.class, ApiTestSupport.TestMail.class})
public abstract class ApiTestSupport {

    public static final String PASSWORD = "correct-horse-1";

    @TestConfiguration
    static class TestMail {
        @Bean
        @Primary
        Mailer capturingMailer() {
            return new CapturingMailer();
        }
    }

    @Autowired
    protected MockMvc mvc;

    /** Signs up only (the account stays unverified). */
    protected void signupOnly(String name, String email, String password) throws Exception {
        String body = """
            {"name":"%s","email":"%s","password":"%s"}""".formatted(name, email, password);
        mvc.perform(post("/api/v1/auth/signup").contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isAccepted());
    }

    /** Opens the link from the most recent verification email. */
    protected void verifyEmail(String email) throws Exception {
        String token = CapturingMailer.tokenIn(email, "Confirm your email");
        mvc.perform(post("/api/v1/auth/verify-email").contentType(MediaType.APPLICATION_JSON).content("{\"token\":\"" + token + "\"}"))
            .andExpect(status().isNoContent());
    }

    protected String login(String email, String password) throws Exception {
        String json = mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"" + email + "\",\"password\":\"" + password + "\"}"))
            .andExpect(status().isOk())
            .andReturn().getResponse().getContentAsString();
        return JsonPath.read(json, "$.token");
    }

    /** Full journey: sign up, confirm the email, sign in. Returns the access token. */
    protected String signup(String name, String email, String password) throws Exception {
        signupOnly(name, email, password);
        verifyEmail(email);
        return login(email, password);
    }

    protected String newUserToken() throws Exception {
        return signup("Test User", "user-" + UUID.randomUUID() + "@example.com", PASSWORD);
    }

    protected static String bearer(String token) {
        return "Bearer " + token;
    }
}
