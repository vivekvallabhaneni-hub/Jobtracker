package com.jobtracker.gmail;

import java.time.Instant;
import java.util.List;

/** The few Google calls we need. The real implementation talks to Google; tests plug in a fake. */
public interface GmailClient {

    record TokenSet(String accessToken, String refreshToken, Instant expiresAt, String scope) {}

    /** One email as read from Gmail. bodyText is used in memory for classification and never stored. */
    record GmailMessage(String id, String threadId, String from, String subject, String snippet, Instant receivedAt, String bodyText) {}

    /** The refresh token / access was revoked or expired: the user has to connect Gmail again. */
    class AuthException extends RuntimeException {
        public AuthException(String message) {
            super(message);
        }
    }

    boolean configured();

    /** URL to send the user to for Google's consent screen. */
    String authorizationUrl(String state);

    TokenSet exchangeCode(String code);

    TokenSet refresh(String refreshToken);

    /** The mailbox address the token belongs to. */
    String profileEmail(String accessToken);

    /** Message IDs matching a Gmail search query, newest first (at most max). */
    List<String> search(String accessToken, String query, int max);

    GmailMessage fetch(String accessToken, String messageId);

    /** Best effort: tells Google to invalidate the token. */
    void revoke(String token);
}
