package com.jobtracker.gmail;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.jobtracker.application.Application;
import com.jobtracker.application.ApplicationRepository;
import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.common.ApiException;

/** Lists the emails the app read and lets the user settle the ones it was not sure about. */
@Service
public class GmailReviewService {

    public record ApplicationRef(UUID id, String companyName, String jobTitle, ApplicationStatus status) {}

    public record Candidate(UUID applicationId, String companyName, String jobTitle, ApplicationStatus status, double score) {}

    public record EmailItem(UUID id, String senderName, String sender, String senderDomain, String subject, String snippet, Instant receivedAt,
                            String classification, ApplicationStatus suggestedStatus, Double confidence, String reason,
                            String state, ApplicationRef application, List<Candidate> candidates) {}

    private final EmailMessageRepository emails;
    private final ApplicationEmailMappingRepository mappings;
    private final ApplicationRepository applications;
    private final EmailProcessor processor;

    public GmailReviewService(EmailMessageRepository emails, ApplicationEmailMappingRepository mappings, ApplicationRepository applications,
                              EmailProcessor processor) {
        this.emails = emails;
        this.mappings = mappings;
        this.applications = applications;
        this.processor = processor;
    }

    /** onlyReview=true: just the ones waiting for the user; false: everything job-related we read (newest first). */
    @Transactional(readOnly = true)
    public List<EmailItem> list(UUID userId, boolean onlyReview) {
        List<EmailMessage> rows = onlyReview
            ? emails.findByUserIdAndProcessingStatusOrderByReceivedAtDesc(userId, EmailMessage.NEEDS_REVIEW, PageRequest.of(0, 100))
            : emails.findRelevant(userId, PageRequest.of(0, 100));
        if (rows.isEmpty()) return List.of();

        Map<UUID, Application> apps = applications.findByUserIdOrderByApplicationDateDesc(userId).stream()
            .collect(Collectors.toMap(Application::getId, Function.identity()));
        Map<UUID, List<ApplicationEmailMapping>> byEmail = mappings.findByEmailMessageIdIn(rows.stream().map(EmailMessage::getId).toList()).stream()
            .collect(Collectors.groupingBy(ApplicationEmailMapping::getEmailMessageId));

        List<EmailItem> out = new ArrayList<>();
        for (EmailMessage e : rows) {
            List<ApplicationEmailMapping> ms = byEmail.getOrDefault(e.getId(), List.of());
            ApplicationRef matched = ms.stream()
                .filter(m -> m.getConfirmationStatus().equals(ApplicationEmailMapping.AUTO) || m.getConfirmationStatus().equals(ApplicationEmailMapping.CONFIRMED))
                .map(m -> ref(apps.get(m.getApplicationId()))).filter(r -> r != null).findFirst().orElse(null);
            List<Candidate> candidates = e.getProcessingStatus().equals(EmailMessage.NEEDS_REVIEW)
                ? ms.stream().filter(m -> m.getConfirmationStatus().equals(ApplicationEmailMapping.PENDING_USER) && apps.containsKey(m.getApplicationId()))
                    .map(m -> {
                        Application a = apps.get(m.getApplicationId());
                        return new Candidate(a.getId(), a.getCompany().getName(), a.getJobTitle(), a.getCurrentStatus(), m.getMatchingConfidence().doubleValue());
                    }).toList()
                : List.of();
            out.add(new EmailItem(e.getId(), e.getSenderName(), e.getSender(), e.getSenderDomain(), e.getSubject(), e.getSnippet(), e.getReceivedAt(),
                e.getClassification(), e.getSuggestedStatus(), e.getClassificationConfidence() == null ? null : e.getClassificationConfidence().doubleValue(),
                e.getReason(), e.getProcessingStatus(), matched, candidates));
        }
        return out;
    }

    /** The user says "this email is about that application" (optionally with the status they want it to set). */
    @Transactional
    public void confirm(UUID userId, UUID emailId, UUID applicationId, ApplicationStatus status) {
        EmailMessage e = emails.findByIdAndUserId(emailId, userId).orElseThrow(() -> ApiException.notFound("Email"));
        Application app = applications.findByIdAndUserId(applicationId, userId).orElseThrow(() -> ApiException.notFound("Application"));
        if (!EmailMessage.NEEDS_REVIEW.equals(e.getProcessingStatus())) {
            throw new ApiException(HttpStatus.CONFLICT, "EMAIL_ALREADY_HANDLED", "This email has already been handled");
        }
        ApplicationStatus target = status != null ? status : e.getSuggestedStatus();

        boolean found = false;
        for (ApplicationEmailMapping m : mappings.findByEmailMessageId(e.getId())) {
            if (m.getApplicationId().equals(app.getId())) {
                m.setConfirmationStatus(ApplicationEmailMapping.CONFIRMED);
                found = true;
            } else {
                m.setConfirmationStatus(ApplicationEmailMapping.REJECTED);
            }
        }
        if (!found) {
            ApplicationEmailMapping m = new ApplicationEmailMapping();
            m.setApplicationId(app.getId());
            m.setEmailMessageId(e.getId());
            m.setConfirmationStatus(ApplicationEmailMapping.CONFIRMED);
            mappings.save(m);
        }
        e.setProcessingStatus(EmailMessage.MATCHED);
        e.setReviewedAt(Instant.now());
        processor.link(app, e, target, e.getClassificationConfidence(), true);
    }

    /** "This email is not about any of my applications." */
    @Transactional
    public void dismiss(UUID userId, UUID emailId) {
        EmailMessage e = emails.findByIdAndUserId(emailId, userId).orElseThrow(() -> ApiException.notFound("Email"));
        if (!EmailMessage.NEEDS_REVIEW.equals(e.getProcessingStatus())) return;
        for (ApplicationEmailMapping m : mappings.findByEmailMessageId(e.getId())) m.setConfirmationStatus(ApplicationEmailMapping.REJECTED);
        e.setProcessingStatus(EmailMessage.IGNORED);
        e.setReviewedAt(Instant.now());
    }

    private static ApplicationRef ref(Application a) {
        return a == null ? null : new ApplicationRef(a.getId(), a.getCompany().getName(), a.getJobTitle(), a.getCurrentStatus());
    }
}
