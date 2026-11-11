package com.jobtracker.gmail;

import java.security.SecureRandom;
import java.time.Instant;
import java.util.HexFormat;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.jobtracker.common.ApiException;
import com.jobtracker.gmail.GmailClient.TokenSet;
import com.jobtracker.security.AuditService;

/** Connecting and disconnecting the user's Gmail (OAuth authorization-code flow, read-only scope). */
@Service
public class GmailConnectionService {

    private static final Logger log = LoggerFactory.getLogger(GmailConnectionService.class);
    private static final long STATE_TTL_SECONDS = 600;

    public record Status(boolean configured, boolean connected, String state, String email, Instant lastSyncedAt, long needsReview) {}

    private final GmailClient client;
    private final TokenCipher cipher;
    private final ConnectedAccountRepository accounts;
    private final EmailMessageRepository emails;
    private final AuditService audit;
    private final SecureRandom random = new SecureRandom();

    public GmailConnectionService(GmailClient client, TokenCipher cipher, ConnectedAccountRepository accounts, EmailMessageRepository emails,
                                  AuditService audit) {
        this.client = client;
        this.cipher = cipher;
        this.accounts = accounts;
        this.emails = emails;
        this.audit = audit;
    }

    @Transactional(readOnly = true)
    public Status status(UUID userId) {
        var account = accounts.findByUserIdAndProvider(userId, ConnectedAccount.GMAIL);
        long review = emails.countByUserIdAndProcessingStatus(userId, EmailMessage.NEEDS_REVIEW);
        return new Status(client.configured(), account.isPresent(), account.map(ConnectedAccount::getConnectionStatus).orElse("NONE"),
            account.map(ConnectedAccount::getProviderEmail).orElse(null), account.map(ConnectedAccount::getLastSyncedAt).orElse(null), review);
    }

    /** The Google consent-screen address. The signed state ties the later callback to this user and expires after 10 minutes. */
    public String authorizationUrl(UUID userId) {
        if (!client.configured()) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "GMAIL_NOT_CONFIGURED", "Gmail connection is not set up on this server yet");
        }
        byte[] nonce = new byte[8];
        random.nextBytes(nonce);
        String payload = userId + "." + (Instant.now().getEpochSecond() + STATE_TTL_SECONDS) + "." + HexFormat.of().formatHex(nonce);
        return client.authorizationUrl(payload + "~" + cipher.sign(payload));
    }

    /** Called when Google sends the browser back with a code. Returns the user the connection was made for. */
    @Transactional
    public UUID complete(String code, String state) {
        UUID userId = userFromState(state);
        TokenSet t;
        String email;
        try {
            t = client.exchangeCode(code);
            email = client.profileEmail(t.accessToken());
        } catch (GmailClient.AuthException e) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "GMAIL_AUTH_FAILED", "Google did not accept the connection");
        }
        if (t.refreshToken() == null || t.refreshToken().isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "GMAIL_NO_REFRESH_TOKEN", "Google did not allow offline access. Remove Job Tracker from your Google account permissions and connect again.");
        }
        ConnectedAccount a = accounts.findByUserIdAndProvider(userId, ConnectedAccount.GMAIL).orElseGet(ConnectedAccount::new);
        boolean sameMailbox = email.equalsIgnoreCase(a.getProviderEmail());
        a.setUserId(userId);
        a.setProvider(ConnectedAccount.GMAIL);
        a.setProviderAccountId(email.toLowerCase());
        a.setProviderEmail(email);
        a.setAccessTokenEncrypted(cipher.encrypt(t.accessToken()));
        a.setRefreshTokenEncrypted(cipher.encrypt(t.refreshToken()));
        a.setTokenExpiry(t.expiresAt());
        a.setScopes(t.scope());
        a.setConnectionStatus(ConnectedAccount.ACTIVE);
        if (!sameMailbox) a.setLastSyncedAt(null); // a different mailbox: start from the beginning
        accounts.save(a);
        audit.record(userId, AuditService.GMAIL_CONNECTED);
        return userId;
    }

    /** Removes the tokens (after telling Google to revoke them) and every email record we kept. Application timelines stay. */
    @Transactional
    public void disconnect(UUID userId) {
        accounts.findByUserIdAndProvider(userId, ConnectedAccount.GMAIL).ifPresent(a -> {
            try {
                client.revoke(cipher.decrypt(a.getRefreshTokenEncrypted()));
            } catch (RuntimeException e) {
                log.warn("Could not revoke Google token for user {}: {}", userId, e.toString());
            }
            accounts.delete(a); // email_messages and their mappings are removed by the database (ON DELETE CASCADE)
            audit.record(userId, AuditService.GMAIL_DISCONNECTED);
        });
    }

    private UUID userFromState(String state) {
        try {
            int cut = state.lastIndexOf('~');
            String payload = state.substring(0, cut);
            if (!cipher.verifySignature(payload, state.substring(cut + 1))) throw new IllegalArgumentException("bad signature");
            String[] parts = payload.split("\\.");
            if (Long.parseLong(parts[1]) < Instant.now().getEpochSecond()) throw new IllegalArgumentException("expired");
            return UUID.fromString(parts[0]);
        } catch (RuntimeException e) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "GMAIL_BAD_STATE", "This connection link is invalid or expired. Start again from Settings.");
        }
    }
}
