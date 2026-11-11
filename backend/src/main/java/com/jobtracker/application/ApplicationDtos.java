package com.jobtracker.application;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.application.Enums.CaptureSource;
import com.jobtracker.application.Enums.EventSource;
import com.jobtracker.application.Enums.EventType;
import com.jobtracker.application.Enums.JobType;
import com.jobtracker.application.Enums.Platform;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/** Request/response bodies for /api/v1/applications. */
public final class ApplicationDtos {

    private ApplicationDtos() {}

    /** companyName / jobTitle may be blank when a jobUrl is given: the server reads them from the link later. */
    public record CreateApplicationRequest(
        @Size(max = 255) String companyName,
        @Size(max = 255) String jobTitle,
        @NotNull Platform platform,
        @Size(max = 2048) String jobUrl,
        @Size(max = 255) String location,
        JobType jobType,
        @Size(max = 50_000) String jobDescription,
        @Size(max = 255) String externalJobId,
        Instant applicationDate,
        ApplicationStatus status,
        CaptureSource captureSource,
        @Size(max = 10_000) String notes,
        /** Optional; derived from jobUrl when absent. */
        @Size(max = 255) String sourceSite) {}

    /** Partial update: null fields are left unchanged. */
    public record UpdateApplicationRequest(
        @Size(max = 255) String companyName,
        @Size(max = 255) String jobTitle,
        Platform platform,
        @Size(max = 2048) String jobUrl,
        @Size(max = 255) String location,
        JobType jobType,
        @Size(max = 50_000) String jobDescription,
        @Size(max = 255) String externalJobId,
        Instant applicationDate,
        @Size(max = 10_000) String notes) {}

    public record StatusChangeRequest(@NotNull ApplicationStatus status, @Size(max = 1000) String note) {}

    public record AddEventRequest(@NotBlank @Size(max = 1000) String description, Instant eventDate) {}

    public record LatestEvent(String description, Instant date) {}

    public record ApplicationSummary(
        UUID id, String companyName, String jobTitle, Platform platform, String sourceSite, String location, JobType jobType,
        ApplicationStatus status, Instant applicationDate, Instant updatedAt, CaptureSource captureSource,
        boolean archived, String jobUrl, LatestEvent latestEvent, boolean needsDetails) {}

    public record EventDto(
        UUID id, EventType type, EventSource source, String description, ApplicationStatus fromStatus,
        ApplicationStatus toStatus, Instant eventDate, BigDecimal confidence, Instant createdAt) {}

    public record ApplicationDetail(
        UUID id, String companyName, String jobTitle, Platform platform, String sourceSite, String jobUrl, String location,
        JobType jobType, String jobDescription, String externalJobId, Instant applicationDate,
        ApplicationStatus status, CaptureSource captureSource, String notes, boolean archived,
        Instant createdAt, Instant updatedAt, boolean needsCompany, boolean needsTitle, List<EventDto> events) {}

    /** Result of "read the details from the job link". outcome: UPDATED, NOTHING_FOUND, LOGIN_REQUIRED, BLOCKED, FETCH_FAILED, ... */
    public record EnrichResponse(ApplicationDetail application, String outcome) {}

    public record PageResponse<T>(List<T> items, int page, int size, long totalItems, int totalPages) {}

    public record LookupResponse(ApplicationSummary match, String matchedBy) {}

    public record SummaryResponse(Map<String, Long> views, Stats stats, Map<String, Long> byPlatform) {}

    public record Stats(long total, long appliedThisMonth, int interviewRatePercent, long reachedInterview,
                        long awaitingResponse, long needsDetails) {}
}
