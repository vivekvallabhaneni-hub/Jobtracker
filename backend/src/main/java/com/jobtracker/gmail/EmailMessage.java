package com.jobtracker.gmail;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

import org.hibernate.annotations.CreationTimestamp;

import com.jobtracker.application.Enums.ApplicationStatus;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.Setter;

/**
 * What we remember about one email: sender, subject and a short snippet. The full text is read in memory only.
 * Emails that turned out not to be about a job keep just their Gmail ID (so they are not fetched again).
 */
@Entity
@Table(name = "email_messages")
@Getter
@Setter
public class EmailMessage {

    public static final String MATCHED = "MATCHED";
    public static final String NEEDS_REVIEW = "NEEDS_REVIEW";
    public static final String IGNORED = "IGNORED";

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    @Column(nullable = false, updatable = false)
    private UUID userId;

    private UUID connectedAccountId;

    @Column(nullable = false)
    private String providerMessageId;

    private String providerThreadId;

    private String sender;

    private String senderName;

    private String senderDomain;

    @Column(columnDefinition = "text")
    private String subject;

    @Column(columnDefinition = "text")
    private String snippet;

    private Instant receivedAt;

    @Column(length = 48)
    private String classification;

    @Column(precision = 4, scale = 3)
    private BigDecimal classificationConfidence;

    @Enumerated(EnumType.STRING)
    @Column(length = 32)
    private ApplicationStatus suggestedStatus;

    @Column(columnDefinition = "text")
    private String reason;

    @Column(nullable = false, length = 32)
    private String processingStatus;

    private Instant reviewedAt;

    @CreationTimestamp
    @Column(nullable = false, updatable = false)
    private Instant createdAt;
}
