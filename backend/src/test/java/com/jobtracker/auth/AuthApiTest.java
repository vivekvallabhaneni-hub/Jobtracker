package com.jobtracker.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;

import com.jobtracker.ApiTestSupport;
import com.jobtracker.CapturingMailer;

class AuthApiTest extends ApiTestSupport {

    @Autowired
    EmailVerificationTokenRepository verifyTokens;
    @Autowired
    PasswordResetTokenRepository resetTokens;

    private static String email(String prefix) {
        return prefix + "-" + UUID.randomUUID() + "@example.com";
    }

    private void postJson(String path, String json, int expectedStatus) throws Exception {
        mvc.perform(post(path).contentType(MediaType.APPLICATION_JSON).content(json))
            .andExpect(status().is(expectedStatus));
    }

    // ---------------------------------------------------------------- email verification

    @Test
    void cannotSignInUntilTheEmailIsConfirmed() throws Exception {
        String email = email("verify");
        signupOnly("Asha Rao", email, "s3cret-passphrase");

        // the signup itself gives no token and no session
        assertThat(CapturingMailer.sentTo(email, "Confirm your email")).isTrue();

        // right password but unconfirmed -> blocked with a specific code; wrong password -> generic
        mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"" + email + "\",\"password\":\"s3cret-passphrase\"}"))
            .andExpect(status().isForbidden())
            .andExpect(jsonPath("$.code").value("EMAIL_NOT_VERIFIED"));
        mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"" + email + "\",\"password\":\"wrong-passphrase\"}"))
            .andExpect(status().isUnauthorized())
            .andExpect(jsonPath("$.code").value("INVALID_CREDENTIALS"));

        verifyEmail(email);
        String token = login(email.toUpperCase(), "s3cret-passphrase"); // email is case-insensitive
        mvc.perform(get("/api/v1/me").header("Authorization", bearer(token)))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.email").value(email))
            .andExpect(jsonPath("$.emailVerified").value(true));
    }

    @Test
    void verificationLinkIsSingleUseAndStoredHashed() throws Exception {
        String email = email("once");
        signupOnly("Once Only", email, "another-long-pass");
        String token = CapturingMailer.tokenIn(email, "Confirm your email");
        assertThat(verifyTokens.findByTokenHash(token)).as("raw token is never stored").isEmpty();

        postJson("/api/v1/auth/verify-email", "{\"token\":\"" + token + "\"}", 204);
        mvc.perform(post("/api/v1/auth/verify-email").contentType(MediaType.APPLICATION_JSON).content("{\"token\":\"" + token + "\"}"))
            .andExpect(status().isBadRequest())
            .andExpect(jsonPath("$.code").value("INVALID_VERIFICATION_TOKEN"));
        postJson("/api/v1/auth/verify-email", "{\"token\":\"made-up-token\"}", 400);
    }

    @Test
    void resendIssuesANewLinkAndCancelsTheOldOne() throws Exception {
        String email = email("resend");
        signupOnly("Re Send", email, "another-long-pass");
        String first = CapturingMailer.tokenIn(email, "Confirm your email");

        postJson("/api/v1/auth/resend-verification", "{\"email\":\"" + email + "\"}", 202);
        String second = CapturingMailer.tokenIn(email, "Confirm your email");
        assertThat(second).isNotEqualTo(first);

        postJson("/api/v1/auth/verify-email", "{\"token\":\"" + first + "\"}", 400);
        postJson("/api/v1/auth/verify-email", "{\"token\":\"" + second + "\"}", 204);

        // an unknown address gets the same answer and no email
        String ghost = email("ghost");
        postJson("/api/v1/auth/resend-verification", "{\"email\":\"" + ghost + "\"}", 202);
        assertThat(CapturingMailer.to(ghost)).isEmpty();
    }

    @Test
    void signupDoesNotRevealWhetherAnEmailIsRegistered() throws Exception {
        String email = email("exists");
        signup("Existing User", email, "s3cret-passphrase");

        String json = "{\"name\":\"Someone Else\",\"email\":\"" + email + "\",\"password\":\"different-long-pass\"}";
        mvc.perform(post("/api/v1/auth/signup").contentType(MediaType.APPLICATION_JSON).content(json))
            .andExpect(status().isAccepted())
            .andExpect(jsonPath("$.status").value("VERIFICATION_SENT")); // identical to a brand-new signup

        // the real owner is told by email, and their password is untouched
        assertThat(CapturingMailer.sentTo(email, "already have a Job Tracker account")).isTrue();
        login(email, "s3cret-passphrase");
        mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"" + email + "\",\"password\":\"different-long-pass\"}"))
            .andExpect(status().isUnauthorized());
    }

    @Test
    void preRegisteringSomeoneElsesAddressDoesNotGiveTheAttackerAccess() throws Exception {
        String victim = email("victim");
        signupOnly("Mallory", victim, "attacker-chosen-pass"); // attacker can't open the victim's mailbox

        mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"" + victim + "\",\"password\":\"attacker-chosen-pass\"}"))
            .andExpect(status().isForbidden()); // never verified, so never in

        // the real owner signs up later: that overwrites the unverified account, so the attacker's password dies
        signupOnly("Real Owner", victim, "my-private-passphrase-9");
        verifyEmail(victim);
        login(victim, "my-private-passphrase-9");
        mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"email\":\"" + victim + "\",\"password\":\"attacker-chosen-pass\"}"))
            .andExpect(status().isUnauthorized());
    }

    // ---------------------------------------------------------------- passwords

    @Test
    void weakPasswordsAreRejectedOnTheServer() throws Exception {
        String email = email("weak");
        for (String pw : new String[] {"short1", "password123456", "Password2024!!", "aaaaaaaaaaaa", "1234567890123", "qwertyuiop12"}) {
            mvc.perform(post("/api/v1/auth/signup").contentType(MediaType.APPLICATION_JSON)
                    .content("{\"name\":\"Weak Tester\",\"email\":\"" + email + "\",\"password\":\"" + pw + "\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("WEAK_PASSWORD"));
        }
        // built from the user's own name / email
        mvc.perform(post("/api/v1/auth/signup").contentType(MediaType.APPLICATION_JSON)
                .content("{\"name\":\"Priyanka Sharma\",\"email\":\"" + email + "\",\"password\":\"priyanka-2026-ok\"}"))
            .andExpect(status().isBadRequest())
            .andExpect(jsonPath("$.code").value("WEAK_PASSWORD"));
        assertThat(CapturingMailer.to(email)).as("no account, no email").isEmpty();
    }

    @Test
    void changingThePasswordCancelsOtherSessionsAndNotifiesTheOwner() throws Exception {
        String email = email("change");
        String oldSession = signup("Chan Ge", email, "first-long-passphrase");
        String otherDevice = login(email, "first-long-passphrase");

        // wrong current password and a weak new one are both refused
        mvc.perform(post("/api/v1/me/password").header("Authorization", bearer(oldSession)).contentType(MediaType.APPLICATION_JSON)
                .content("{\"currentPassword\":\"not-my-password\",\"newPassword\":\"second-long-passphrase\"}"))
            .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("WRONG_PASSWORD"));
        mvc.perform(post("/api/v1/me/password").header("Authorization", bearer(oldSession)).contentType(MediaType.APPLICATION_JSON)
                .content("{\"currentPassword\":\"first-long-passphrase\",\"newPassword\":\"password1234\"}"))
            .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("WEAK_PASSWORD"));

        String response = mvc.perform(post("/api/v1/me/password").header("Authorization", bearer(oldSession)).contentType(MediaType.APPLICATION_JSON)
                .content("{\"currentPassword\":\"first-long-passphrase\",\"newPassword\":\"second-long-passphrase\"}"))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        String fresh = com.jayway.jsonpath.JsonPath.read(response, "$.token");

        mvc.perform(get("/api/v1/me").header("Authorization", bearer(oldSession))).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/me").header("Authorization", bearer(otherDevice))).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/me").header("Authorization", bearer(fresh))).andExpect(status().isOk());
        assertThat(CapturingMailer.sentTo(email, "password was changed")).isTrue();
        login(email, "second-long-passphrase");
    }

    @Test
    void passwordResetEndsEverySessionAndWorksOnce() throws Exception {
        String email = email("reset");
        String session = signup("Re Set", email, "old-long-passphrase");

        postJson("/api/v1/auth/forgot-password", "{\"email\":\"" + email + "\"}", 202);
        postJson("/api/v1/auth/forgot-password", "{\"email\":\"" + email("nobody") + "\"}", 202); // same answer for unknown emails
        String token = CapturingMailer.tokenIn(email, "Reset your Job Tracker password");
        assertThat(resetTokens.findByTokenHash(token)).as("raw token is never stored").isEmpty();

        // a weak replacement is refused and does not burn the link
        postJson("/api/v1/auth/reset-password", "{\"token\":\"" + token + "\",\"password\":\"password123456\"}", 400);
        String body = "{\"token\":\"" + token + "\",\"password\":\"brand-new-passphrase\"}";
        postJson("/api/v1/auth/reset-password", body, 204);
        postJson("/api/v1/auth/reset-password", body, 400); // single use

        mvc.perform(get("/api/v1/me").header("Authorization", bearer(session))).andExpect(status().isUnauthorized());
        login(email, "brand-new-passphrase");
        assertThat(CapturingMailer.sentTo(email, "password was changed")).isTrue();
    }

    // ---------------------------------------------------------------- sessions & activity

    @Test
    void logOutEverywhereCancelsAllTokens() throws Exception {
        String email = email("everywhere");
        String laptop = signup("Every Where", email, "long-secure-passphrase");
        String extension = login(email, "long-secure-passphrase");

        mvc.perform(post("/api/v1/me/sessions/revoke").header("Authorization", bearer(laptop))).andExpect(status().isNoContent());
        mvc.perform(get("/api/v1/applications").header("Authorization", bearer(laptop))).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/applications").header("Authorization", bearer(extension))).andExpect(status().isUnauthorized());
        String again = login(email, "long-secure-passphrase");
        mvc.perform(get("/api/v1/applications").header("Authorization", bearer(again))).andExpect(status().isOk());
    }

    @Test
    void securityActivityIsRecordedForTheOwnerOnly() throws Exception {
        String email = email("audit");
        String token = signup("Aud It", email, "long-secure-passphrase");
        mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
            .content("{\"email\":\"" + email + "\",\"password\":\"wrong-long-passphrase\"}"));

        mvc.perform(get("/api/v1/me/security-events").header("Authorization", bearer(token)))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$[?(@.type=='SIGNUP')]").exists())
            .andExpect(jsonPath("$[?(@.type=='EMAIL_VERIFIED')]").exists())
            .andExpect(jsonPath("$[?(@.type=='LOGIN')]").exists())
            .andExpect(jsonPath("$[?(@.type=='LOGIN_FAILED')]").exists());

        String other = newUserToken();
        mvc.perform(get("/api/v1/me/security-events").header("Authorization", bearer(other)))
            .andExpect(jsonPath("$[?(@.type=='LOGIN_FAILED')]").doesNotExist());
    }

    @Test
    void tokensStopWorkingWhenTheAccountIsDeleted() throws Exception {
        String token = newUserToken();
        mvc.perform(delete("/api/v1/me").header("Authorization", bearer(token))).andExpect(status().isOk());
        mvc.perform(get("/api/v1/me").header("Authorization", bearer(token))).andExpect(status().isUnauthorized());
    }

    // ---------------------------------------------------------------- misc

    @Test
    void rejectsMissingOrForgedTokensAndBadInput() throws Exception {
        mvc.perform(get("/api/v1/applications")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/applications").header("Authorization", "Bearer not-a-jwt")).andExpect(status().isUnauthorized());
        // a token signed with some other key
        String forged = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIwMDAwMDAwMC0wMDAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDAiLCJ2ZXIiOjAsImlzcyI6ImpvYnRyYWNrZXIifQ.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
        mvc.perform(get("/api/v1/applications").header("Authorization", "Bearer " + forged)).andExpect(status().isUnauthorized());

        mvc.perform(post("/api/v1/auth/signup").contentType(MediaType.APPLICATION_JSON)
                .content("{\"name\":\"\",\"email\":\"not-an-email\",\"password\":\"\"}"))
            .andExpect(status().isBadRequest())
            .andExpect(jsonPath("$.code").value("VALIDATION_FAILED"));
    }

    @Test
    void googleLoginIsDisabledWithoutClientId() throws Exception {
        mvc.perform(post("/api/v1/auth/google").contentType(MediaType.APPLICATION_JSON).content("{\"idToken\":\"x\"}"))
            .andExpect(status().isServiceUnavailable())
            .andExpect(jsonPath("$.code").value("GOOGLE_NOT_CONFIGURED"));
    }

    @Test
    void responsesCarrySecurityHeaders() throws Exception {
        String token = newUserToken();
        mvc.perform(get("/api/v1/me").header("Authorization", bearer(token)))
            .andExpect(header().string("X-Content-Type-Options", "nosniff"))
            .andExpect(header().string("X-Frame-Options", "DENY"))
            .andExpect(header().string("Referrer-Policy", "no-referrer"))
            .andExpect(header().string("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"))
            .andExpect(header().exists("Permissions-Policy"))
            .andExpect(header().string("Cache-Control", org.hamcrest.Matchers.containsString("no-store")));
    }
}
