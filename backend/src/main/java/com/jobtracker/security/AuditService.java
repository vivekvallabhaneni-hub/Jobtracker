package com.jobtracker.security;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Records security-relevant events for the account owner to review. */
@Service
public class AuditService {

    private static final Logger log = LoggerFactory.getLogger("audit");

    public static final String SIGNUP = "SIGNUP";
    public static final String EMAIL_VERIFIED = "EMAIL_VERIFIED";
    public static final String LOGIN = "LOGIN";
    public static final String LOGIN_GOOGLE = "LOGIN_GOOGLE";
    public static final String LOGIN_FAILED = "LOGIN_FAILED";
    public static final String PASSWORD_RESET_REQUESTED = "PASSWORD_RESET_REQUESTED";
    public static final String PASSWORD_RESET = "PASSWORD_RESET";
    public static final String PASSWORD_CHANGED = "PASSWORD_CHANGED";
    public static final String SESSIONS_REVOKED = "SESSIONS_REVOKED";
    public static final String DATA_EXPORTED = "DATA_EXPORTED";
    public static final String GMAIL_CONNECTED = "GMAIL_CONNECTED";
    public static final String GMAIL_DISCONNECTED = "GMAIL_DISCONNECTED";

    public record Entry(UUID id, String type, String ip, String device, Instant at) {}

    private final AuditEventRepository events;

    public AuditService(AuditEventRepository events) {
        this.events = events;
    }

    /** Joins the caller's transaction (needed when the user row itself was created in that same transaction). */
    @Transactional
    public void record(UUID userId, String type) {
        write(userId, type);
    }

    /** Own transaction, kept even if the caller's transaction is read-only or rolls back (e.g. failed logins). */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void recordDetached(UUID userId, String type) {
        write(userId, type);
    }

    private void write(UUID userId, String type) {
        String ip = RequestInfo.ip();
        log.info("{} userId={} ip={}", type, userId, ip);
        AuditEvent e = new AuditEvent();
        e.setUserId(userId);
        e.setEventType(type);
        e.setIpAddress(ip);
        e.setUserAgent(RequestInfo.userAgent());
        events.save(e);
    }

    @Transactional(readOnly = true)
    public List<Entry> recent(UUID userId) {
        return events.findTop30ByUserIdOrderByCreatedAtDesc(userId).stream()
            .map(e -> new Entry(e.getId(), e.getEventType(), e.getIpAddress(), e.getUserAgent(), e.getCreatedAt())).toList();
    }
}
