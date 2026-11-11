package com.jobtracker.auth;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;

import com.jobtracker.ApiTestSupport;

/** The rate limits are switched back ON for this class (they are off in the other tests). */
@TestPropertySource(properties = "app.security.rate-limits.enabled=true")
class RateLimitApiTest extends ApiTestSupport {

    private void attempt(String email, String password, int expected) throws Exception {
        mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"" + email + "\",\"password\":\"" + password + "\"}"))
            .andExpect(status().is(expected));
    }

    @Test
    void repeatedWrongPasswordsLockTheEmailEvenForTheRightPassword() throws Exception {
        String email = "lock-" + UUID.randomUUID() + "@example.com";
        signup("Lock Me", email, "long-secure-passphrase");

        for (int i = 0; i < 5; i++) attempt(email, "wrong-guess-" + i, 401);

        // locked: the correct password is refused too, with a wait time
        mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"" + email + "\",\"password\":\"long-secure-passphrase\"}"))
            .andExpect(status().isTooManyRequests())
            .andExpect(jsonPath("$.code").value("RATE_LIMITED"))
            .andExpect(header().exists("Retry-After"));
    }

    @Test
    void unknownEmailsAreLimitedTheSameWay() throws Exception {
        String ghost = "ghost-" + UUID.randomUUID() + "@example.com";
        for (int i = 0; i < 5; i++) attempt(ghost, "wrong-guess-" + i, 401);
        attempt(ghost, "wrong-guess-again", 429); // no difference between "no such account" and "real account"
    }

    @Test
    void emailSendingEndpointsAreThrottledPerAddress() throws Exception {
        for (int i = 0; i < 10; i++) {
            mvc.perform(post("/api/v1/auth/forgot-password").contentType(MediaType.APPLICATION_JSON)
                    .content("{\"email\":\"flood-" + i + "@example.com\"}"))
                .andExpect(status().isAccepted());
        }
        mvc.perform(post("/api/v1/auth/forgot-password").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"flood-11@example.com\"}"))
            .andExpect(status().isTooManyRequests());
    }
}
