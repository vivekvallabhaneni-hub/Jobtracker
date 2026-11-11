package com.jobtracker.gmail;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.jobtracker.application.Application;
import com.jobtracker.application.ApplicationEvent;
import com.jobtracker.application.ApplicationEventRepository;
import com.jobtracker.application.ApplicationRepository;
import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.application.Enums.EventSource;
import com.jobtracker.application.Enums.EventType;
import com.jobtracker.gmail.ApplicationMatcher.Candidate;
import com.jobtracker.gmail.ApplicationMatcher.Decision;
import com.jobtracker.gmail.ApplicationMatcher.Outcome;
import com.jobtracker.gmail.ApplicationMatcher.Scored;
import com.jobtracker.gmail.EmailClassifier.Kind;
import com.jobtracker.gmail.GmailClient.GmailMessage;

/** Turns one fetched email into: ignored, a timeline entry / status change on an application, or a "please check this" item. */
@Service
public class EmailProcessor {

    public enum Result { UPDATED, LOGGED, REVIEW, IGNORED }

    /** Emails below these scores are only suggested to the user, never applied on their own. */
    static final double AUTO_APPLY = 0.8;
    static final double AUTO_APPLY_REJECTION = 0.88;

    private final EmailMessageRepository emails;
    private final ApplicationEmailMappingRepository mappings;
    private final ApplicationRepository applications;
    private final ApplicationEventRepository events;

    public EmailProcessor(EmailMessageRepository emails, ApplicationEmailMappingRepository mappings,
                          ApplicationRepository applications, ApplicationEventRepository events) {
        this.emails = emails;
        this.mappings = mappings;
        this.applications = applications;
        this.events = events;
    }

    @Transactional
    public Result process(UUID userId, UUID accountId, String accountEmail, GmailMessage msg) {
        Senders.Sender sender = Senders.parse(msg.from());
        if (sender.address().equalsIgnoreCase(accountEmail) || Senders.isJobBoard(sender.domain())) return ignored(userId, accountId, msg);

        EmailClassifier.Result cls = EmailClassifier.classify(msg.subject(), msg.bodyText());
        if (cls.kind() == Kind.NONE) return ignored(userId, accountId, msg);

        List<Candidate> candidates = applications.findByUserIdOrderByApplicationDateDesc(userId).stream()
            .filter(a -> a.getArchivedAt() == null)
            .map(a -> new Candidate(a.getId(), a.getCompany().getName(), a.getJobTitle(), a.getExternalJobId(), a.getApplicationDate(),
                a.isNeedsCompany(), a.isNeedsTitle()))
            .toList();
        Decision decision = ApplicationMatcher.decide(new ApplicationMatcher.Email(sender, msg.subject(), msg.bodyText(), msg.receivedAt()), candidates);
        if (decision.outcome() == Outcome.NONE && cls.kind() == Kind.CONFIRMATION) return ignored(userId, accountId, msg);

        EmailMessage e = new EmailMessage();
        e.setUserId(userId);
        e.setConnectedAccountId(accountId);
        e.setProviderMessageId(msg.id());
        e.setProviderThreadId(msg.threadId());
        e.setSender(sender.address());
        e.setSenderName(cut(sender.name(), 255));
        e.setSenderDomain(sender.domain());
        e.setSubject(cut(msg.subject(), 300));
        e.setSnippet(cut(msg.snippet(), 200));
        e.setReceivedAt(msg.receivedAt());
        e.setClassification(cls.kind().name());
        e.setClassificationConfidence(BigDecimal.valueOf(cls.confidence()));
        e.setSuggestedStatus(cls.status());

        double needed = cls.kind() == Kind.REJECTED ? AUTO_APPLY_REJECTION : AUTO_APPLY;
        Scored best = decision.best();
        if (decision.outcome() == Outcome.AUTO && cls.confidence() >= needed) {
            Application app = applications.findByIdAndUserId(best.applicationId(), userId).orElseThrow();
            e.setProcessingStatus(EmailMessage.MATCHED);
            e.setReason(cls.reason() + ". Matched: " + best.why());
            emails.save(e);
            saveMapping(app.getId(), e.getId(), best.total(), ApplicationEmailMapping.AUTO);
            return link(app, e, cls.status(), e.getClassificationConfidence(), false) ? Result.UPDATED : Result.LOGGED;
        }

        e.setProcessingStatus(EmailMessage.NEEDS_REVIEW);
        e.setReason(cls.reason() + (decision.outcome() == Outcome.NONE ? ". No application of yours matches this company."
            : decision.outcome() == Outcome.REVIEW ? ". Could be more than one application, or not certain which." : ". Not sure enough to change the status on its own."));
        emails.save(e);
        for (Scored s : decision.ranked()) saveMapping(s.applicationId(), e.getId(), s.total(), ApplicationEmailMapping.PENDING_USER);
        return Result.REVIEW;
    }

    /**
     * Records the email on the application's timeline and, when it moves things forward, updates the status.
     * Automatic updates never go backwards, never override an offer/rejection or a withdrawal, and ignore emails older
     * than a change the user already made. force=true (the user picked it) skips those checks.
     *
     * @return true when the status changed
     */
    @Transactional
    public boolean link(Application app, EmailMessage email, ApplicationStatus target, BigDecimal confidence, boolean force) {
        ApplicationStatus current = app.getCurrentStatus();
        Instant when = email.getReceivedAt() != null ? email.getReceivedAt() : Instant.now();
        boolean change = target != null && target != current && (force || mayChange(app.getId(), current, target, when));

        String who = email.getSenderName() != null && !email.getSenderName().isBlank() ? email.getSenderName() : email.getSender();
        String text = "Email from " + who + ": \"" + cut(email.getSubject(), 120) + "\"";
        ApplicationEvent ev;
        if (change) {
            ev = ApplicationEvent.of(app.getId(), EventType.STATUS_CHANGED, EventSource.EMAIL, text);
            ev.setFromStatus(current);
            ev.setToStatus(target);
            app.setCurrentStatus(target);
        } else {
            ev = ApplicationEvent.of(app.getId(), EventType.EMAIL_RECEIVED, EventSource.EMAIL,
                text + (target != null && target != current && target != ApplicationStatus.APPLIED ? " (status kept as " + current + ")" : ""));
        }
        ev.setEventDate(when);
        ev.setConfidenceScore(confidence);
        events.save(ev);
        app.setUpdatedAt(Instant.now());
        applications.save(app);
        return change;
    }

    private boolean mayChange(UUID applicationId, ApplicationStatus current, ApplicationStatus target, Instant when) {
        if (!progresses(current, target)) return false;
        // someone (the user, or a later email) already changed the status after this email was sent; creating the record doesn't count
        return events.findByApplicationIdOrderByEventDateAscCreatedAtAsc(applicationId).stream()
            .noneMatch(ev -> ev.getEventType() == EventType.STATUS_CHANGED && ev.getEventDate().isAfter(when));
    }

    static boolean progresses(ApplicationStatus current, ApplicationStatus target) {
        if (current == ApplicationStatus.WITHDRAWN) return false;
        if (target == ApplicationStatus.APPLIED) return current == ApplicationStatus.SAVED;
        if (current == ApplicationStatus.REJECTED || current == ApplicationStatus.OFFER) return false;
        if (target == ApplicationStatus.REJECTED || target == ApplicationStatus.OFFER) return true;
        return rank(target) > rank(current);
    }

    private static int rank(ApplicationStatus s) {
        return switch (s) {
            case SAVED -> 0;
            case APPLIED, NO_RESPONSE -> 1;
            case SHORTLISTED -> 2;
            case ASSESSMENT -> 3;
            case INTERVIEW -> 4;
            case OFFER, REJECTED, WITHDRAWN -> 5;
        };
    }

    private void saveMapping(UUID applicationId, UUID emailId, double score, String state) {
        ApplicationEmailMapping m = new ApplicationEmailMapping();
        m.setApplicationId(applicationId);
        m.setEmailMessageId(emailId);
        m.setMatchingConfidence(BigDecimal.valueOf(score));
        m.setConfirmationStatus(state);
        mappings.save(m);
    }

    private Result ignored(UUID userId, UUID accountId, GmailMessage msg) {
        EmailMessage e = new EmailMessage();
        e.setUserId(userId);
        e.setConnectedAccountId(accountId);
        e.setProviderMessageId(msg.id()); // nothing else is kept for mail that is not about a job
        e.setProcessingStatus(EmailMessage.IGNORED);
        emails.save(e);
        return Result.IGNORED;
    }

    static String cut(String s, int max) {
        if (s == null) return null;
        String t = s.strip();
        return t.length() <= max ? t : t.substring(0, max - 1) + "…";
    }
}
