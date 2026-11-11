package com.jobtracker.gmail;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import com.jobtracker.application.Application;
import com.jobtracker.application.ApplicationRepository;
import com.jobtracker.common.ApiException;
import com.jobtracker.gmail.GmailClient.AuthException;
import com.jobtracker.gmail.GmailClient.GmailMessage;
import com.jobtracker.gmail.GmailClient.TokenSet;

/**
 * Reads new hiring-related mail from the connected Gmail and hands each message to {@link EmailProcessor}.
 * Only candidate mail is requested (a Gmail search for hiring words, minus promotions/social/sent/spam), messages already
 * seen are skipped, and they are processed oldest first so a confirmation, an interview invite and a rejection that
 * arrive together are applied in the order they happened.
 */
@Service
public class GmailSyncService {

    private static final Logger log = LoggerFactory.getLogger(GmailSyncService.class);

    static final int MAX_LISTED = 500;
    static final int MAX_NEW_PER_RUN = 100;
    private static final String KEYWORDS = "(application OR applied OR applying OR interview OR candidate OR candidature OR shortlisted OR "
        + "assessment OR offer OR hiring OR recruitment OR recruiter OR position OR opportunity OR \"your profile\")";

    public record Summary(int checked, int updated, int needsReview, int ignored, int failed, boolean moreToCome) {}

    private final ConnectedAccountRepository accounts;
    private final GmailClient client;
    private final TokenCipher cipher;
    private final EmailMessageRepository emails;
    private final EmailProcessor processor;
    private final ApplicationRepository applications;
    private final Set<UUID> running = ConcurrentHashMap.newKeySet();

    public GmailSyncService(ConnectedAccountRepository accounts, GmailClient client, TokenCipher cipher, EmailMessageRepository emails,
                            EmailProcessor processor, ApplicationRepository applications) {
        this.accounts = accounts;
        this.client = client;
        this.cipher = cipher;
        this.emails = emails;
        this.processor = processor;
        this.applications = applications;
    }

    public Summary sync(UUID userId) {
        ConnectedAccount account = accounts.findByUserIdAndProvider(userId, ConnectedAccount.GMAIL)
            .orElseThrow(() -> new ApiException(HttpStatus.CONFLICT, "GMAIL_NOT_CONNECTED", "Gmail is not connected"));
        if (!ConnectedAccount.ACTIVE.equals(account.getConnectionStatus())) throw reconnect();
        if (!running.add(userId)) throw new ApiException(HttpStatus.CONFLICT, "GMAIL_SYNC_RUNNING", "Already checking your inbox, try again in a moment");
        try {
            return run(userId, account);
        } finally {
            running.remove(userId);
        }
    }

    private Summary run(UUID userId, ConnectedAccount account) {
        Instant startedAt = Instant.now();
        int updated = 0, review = 0, ignored = 0, failed = 0;
        List<GmailMessage> fetched = new ArrayList<>();
        boolean more;
        try {
            String token = accessToken(account);
            List<String> ids = client.search(token, query(userId, account), MAX_LISTED);
            Set<String> known = ids.isEmpty() ? Set.of() : Set.copyOf(emails.findKnownProviderIds(userId, ids));
            List<String> fresh = ids.stream().filter(id -> !known.contains(id)).toList();
            more = fresh.size() > MAX_NEW_PER_RUN || ids.size() >= MAX_LISTED;
            for (String id : fresh.subList(0, Math.min(MAX_NEW_PER_RUN, fresh.size()))) {
                try {
                    fetched.add(client.fetch(token, id));
                } catch (AuthException e) {
                    throw e;
                } catch (RuntimeException e) {
                    failed++;
                    log.warn("Could not read Gmail message for user {}: {}", userId, e.toString());
                }
            }
        } catch (AuthException e) {
            account.setConnectionStatus(ConnectedAccount.EXPIRED);
            accounts.save(account);
            throw reconnect();
        }

        fetched.sort(Comparator.comparing(GmailMessage::receivedAt));
        for (GmailMessage msg : fetched) {
            try {
                switch (processor.process(userId, account.getId(), account.getProviderEmail(), msg)) {
                    case UPDATED, LOGGED -> updated++;
                    case REVIEW -> review++;
                    case IGNORED -> ignored++;
                }
            } catch (DataIntegrityViolationException e) {
                // another run stored the same message first: nothing to do
            } catch (RuntimeException e) {
                failed++;
                log.warn("Could not process Gmail message for user {}: {}", userId, e.toString());
            }
        }

        if (!more && failed == 0) {
            account.setLastSyncedAt(startedAt);
            accounts.save(account);
        }
        return new Summary(fetched.size(), updated, review, ignored, failed, more);
    }

    /** Hiring-related mail since the last check (first time: since a little before the user's earliest application, at most 90 days back). */
    private String query(UUID userId, ConnectedAccount account) {
        Instant now = Instant.now();
        Instant after;
        if (account.getLastSyncedAt() != null) {
            after = account.getLastSyncedAt().minus(Duration.ofHours(6)); // overlap: already-seen mail is skipped by ID
        } else {
            Instant earliest = applications.findByUserIdOrderByApplicationDateDesc(userId).stream()
                .filter(a -> a.getArchivedAt() == null).map(Application::getApplicationDate).min(Comparator.naturalOrder()).orElse(now.minus(Duration.ofDays(30)));
            after = earliest.minus(Duration.ofDays(2));
            Instant oldest = now.minus(Duration.ofDays(90));
            Instant newest = now.minus(Duration.ofDays(14));
            if (after.isBefore(oldest)) after = oldest;
            if (after.isAfter(newest)) after = newest;
        }
        return "after:" + after.getEpochSecond() + " -in:sent -in:spam -in:trash -category:promotions -category:social " + KEYWORDS;
    }

    private String accessToken(ConnectedAccount account) {
        if (account.getAccessTokenEncrypted() != null && account.getTokenExpiry() != null
            && account.getTokenExpiry().isAfter(Instant.now().plusSeconds(60))) {
            return cipher.decrypt(account.getAccessTokenEncrypted());
        }
        TokenSet t = client.refresh(cipher.decrypt(account.getRefreshTokenEncrypted()));
        account.setAccessTokenEncrypted(cipher.encrypt(t.accessToken()));
        account.setTokenExpiry(t.expiresAt());
        if (t.refreshToken() != null) account.setRefreshTokenEncrypted(cipher.encrypt(t.refreshToken()));
        accounts.save(account);
        return t.accessToken();
    }

    static ApiException reconnect() {
        return new ApiException(HttpStatus.CONFLICT, "GMAIL_RECONNECT_NEEDED", "Gmail access expired or was removed. Connect Gmail again.");
    }

    /** Background sync for every connected user; one user's failure never stops the others. */
    public void syncAll() {
        for (ConnectedAccount a : accounts.findByProviderAndConnectionStatus(ConnectedAccount.GMAIL, ConnectedAccount.ACTIVE)) {
            try {
                sync(a.getUserId());
            } catch (RuntimeException e) {
                log.warn("Background Gmail sync failed for user {}: {}", a.getUserId(), e.toString());
            }
        }
    }
}
