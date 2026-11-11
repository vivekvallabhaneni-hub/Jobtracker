package com.jobtracker.application;

import java.time.Instant;
import java.util.UUID;

import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.application.Enums.CaptureSource;
import com.jobtracker.application.Enums.JobType;
import com.jobtracker.application.Enums.Platform;
import com.jobtracker.company.Company;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.Setter;

@Entity
@Table(name = "applications")
@Getter
@Setter
public class Application {

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    /** Owner. Every query filters on this column (strict per-user isolation). */
    @Column(nullable = false, updatable = false)
    private UUID userId;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "company_id", nullable = false)
    private Company company;

    @Column(nullable = false)
    private String jobTitle;

    @Column(columnDefinition = "text")
    private String jobUrl;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 32)
    private Platform platform;

    /** Website the application was made on, e.g. "careers.acme.com" (no "www."). */
    private String sourceSite;

    private String location;

    @Enumerated(EnumType.STRING)
    @Column(length = 32)
    private JobType jobType;

    @Column(columnDefinition = "text")
    private String jobDescription;

    private String externalJobId;

    @Column(nullable = false)
    private Instant applicationDate;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 32)
    private ApplicationStatus currentStatus;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 32)
    private CaptureSource captureSource;

    @Column(columnDefinition = "text")
    private String notes;

    private Instant archivedAt;

    /** True while the company / role are placeholders (saved from a job link only). Cleared by enrichment or by the user. */
    @Column(nullable = false)
    private boolean needsCompany;

    @Column(nullable = false)
    private boolean needsTitle;

    @Column(nullable = false)
    private int enrichmentAttempts;

    private Instant enrichmentAttemptedAt;

    public boolean needsDetails() {
        return needsCompany || needsTitle;
    }

    @CreationTimestamp
    @Column(nullable = false, updatable = false)
    private Instant createdAt;

    @UpdateTimestamp
    @Column(nullable = false)
    private Instant updatedAt;
}
