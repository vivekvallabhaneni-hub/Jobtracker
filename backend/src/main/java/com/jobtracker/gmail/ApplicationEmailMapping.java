package com.jobtracker.gmail;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

import org.hibernate.annotations.CreationTimestamp;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.Setter;

/** Links an email to an application: AUTO (matched confidently), PENDING_USER (a suggestion), CONFIRMED or REJECTED by the user. */
@Entity
@Table(name = "application_email_mappings")
@Getter
@Setter
public class ApplicationEmailMapping {

    public static final String AUTO = "AUTO";
    public static final String PENDING_USER = "PENDING_USER";
    public static final String CONFIRMED = "CONFIRMED";
    public static final String REJECTED = "REJECTED";

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    @Column(nullable = false, updatable = false)
    private UUID applicationId;

    @Column(nullable = false, updatable = false)
    private UUID emailMessageId;

    @Column(precision = 4, scale = 3)
    private BigDecimal matchingConfidence;

    @Column(nullable = false, length = 32)
    private String confirmationStatus;

    @CreationTimestamp
    @Column(nullable = false, updatable = false)
    private Instant createdAt;
}
