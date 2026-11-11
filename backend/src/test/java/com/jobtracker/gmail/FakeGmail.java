package com.jobtracker.gmail;

import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;

/** Stands in for Google: a mailbox the test fills with messages, and a record of what the app asked for. */
public class FakeGmail implements GmailClient {

    public final Map<String, GmailMessage> mailbox = new LinkedHashMap<>();
    public final List<String> revoked = new ArrayList<>();
    public final List<String> queries = new ArrayList<>();
    public boolean rejectAccess = false;
    public String mailboxAddress = "me@gmail.test";

    public void reset() {
        mailbox.clear();
        revoked.clear();
        queries.clear();
        rejectAccess = false;
    }

    public void add(String id, String from, String subject, String body, Instant at) {
        mailbox.put(id, new GmailMessage(id, "t-" + id, from, subject, body.length() > 100 ? body.substring(0, 100) : body, at, body));
    }

    @Override
    public boolean configured() {
        return true;
    }

    @Override
    public String authorizationUrl(String state) {
        return "https://accounts.example.test/auth?state=" + state;
    }

    @Override
    public TokenSet exchangeCode(String code) {
        if (!code.equals("good-code")) throw new AuthException("bad code");
        return new TokenSet("access-token-AAA", "refresh-token-SECRET", Instant.now().plusSeconds(3600), "gmail.readonly");
    }

    @Override
    public TokenSet refresh(String refreshToken) {
        if (rejectAccess) throw new AuthException("revoked");
        return new TokenSet("access-token-BBB", refreshToken, Instant.now().plusSeconds(3600), "gmail.readonly");
    }

    @Override
    public String profileEmail(String accessToken) {
        return mailboxAddress;
    }

    @Override
    public List<String> search(String accessToken, String query, int max) {
        if (rejectAccess) throw new AuthException("revoked");
        queries.add(query);
        return mailbox.values().stream().sorted((a, b) -> b.receivedAt().compareTo(a.receivedAt())).map(GmailMessage::id).limit(max).toList();
    }

    @Override
    public GmailMessage fetch(String accessToken, String messageId) {
        return mailbox.get(messageId);
    }

    @Override
    public void revoke(String token) {
        revoked.add(token);
    }

    @TestConfiguration
    public static class Config {
        @Bean
        @Primary
        FakeGmail fakeGmail() {
            return new FakeGmail();
        }
    }
}
