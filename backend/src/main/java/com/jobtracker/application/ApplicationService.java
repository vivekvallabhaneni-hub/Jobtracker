package com.jobtracker.application;

import java.net.URI;
import java.net.URISyntaxException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.YearMonth;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.jobtracker.application.ApplicationDtos.AddEventRequest;
import com.jobtracker.application.ApplicationDtos.ApplicationDetail;
import com.jobtracker.application.ApplicationDtos.ApplicationSummary;
import com.jobtracker.application.ApplicationDtos.CreateApplicationRequest;
import com.jobtracker.application.ApplicationDtos.EventDto;
import com.jobtracker.application.ApplicationDtos.LatestEvent;
import com.jobtracker.application.ApplicationDtos.LookupResponse;
import com.jobtracker.application.ApplicationDtos.PageResponse;
import com.jobtracker.application.ApplicationDtos.Stats;
import com.jobtracker.application.ApplicationDtos.StatusChangeRequest;
import com.jobtracker.application.ApplicationDtos.SummaryResponse;
import com.jobtracker.application.ApplicationDtos.UpdateApplicationRequest;
import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.application.Enums.CaptureSource;
import com.jobtracker.application.Enums.EventSource;
import com.jobtracker.application.Enums.EventType;
import com.jobtracker.application.Enums.Platform;
import com.jobtracker.application.Enums.View;
import com.jobtracker.common.ApiException;
import com.jobtracker.company.CompanyService;

import jakarta.persistence.criteria.Predicate;

@Service
public class ApplicationService {

    /** Shown until the real values are read from the job link or entered by the user. */
    static final String UNKNOWN_TITLE = "Role not detected";
    static final String UNKNOWN_COMPANY = "Unknown company";

    private static <T> T firstNonNull(T a, T b) {
        return a != null ? a : b;
    }

    private static final Set<String> TRACKING_PARAMS = Set.of("trk", "trackingid", "refid", "fbclid", "gclid", "ref", "src");
    private static final Set<ApplicationStatus> INTERVIEW_OR_LATER = EnumSet.of(ApplicationStatus.INTERVIEW, ApplicationStatus.OFFER);

    private final ApplicationRepository applications;
    private final ApplicationEventRepository events;
    private final CompanyService companies;

    private final ApplicationEventPublisher publisher;

    public ApplicationService(ApplicationRepository applications, ApplicationEventRepository events, CompanyService companies,
                              ApplicationEventPublisher publisher) {
        this.applications = applications;
        this.events = events;
        this.companies = companies;
        this.publisher = publisher;
    }

    // ---------------------------------------------------------------- queries

    @Transactional(readOnly = true)
    public PageResponse<ApplicationSummary> list(UUID userId, View view, String q, Platform platform,
                                                 LocalDate from, LocalDate to, String sort, int page, int size) {
        Specification<Application> spec = (root, query, cb) -> {
            List<Predicate> ps = new ArrayList<>();
            ps.add(cb.equal(root.get("userId"), userId));
            View v = view == null ? View.ALL : view;
            if (v == View.ARCHIVED) {
                ps.add(cb.isNotNull(root.get("archivedAt")));
            } else {
                ps.add(cb.isNull(root.get("archivedAt")));
                if (v != View.ALL) ps.add(cb.equal(root.get("currentStatus"), ApplicationStatus.valueOf(v.name())));
            }
            if (q != null && !q.isBlank()) {
                String like = "%" + q.trim().toLowerCase(Locale.ROOT).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%";
                ps.add(cb.or(
                    cb.like(cb.lower(root.get("jobTitle")), like, '\\'),
                    cb.like(cb.lower(root.get("company").get("name")), like, '\\')));
            }
            if (platform != null) ps.add(cb.equal(root.get("platform"), platform));
            if (from != null) ps.add(cb.greaterThanOrEqualTo(root.get("applicationDate"), from.atStartOfDay(ZoneOffset.UTC).toInstant()));
            if (to != null) ps.add(cb.lessThan(root.get("applicationDate"), to.plusDays(1).atStartOfDay(ZoneOffset.UTC).toInstant()));
            return cb.and(ps.toArray(Predicate[]::new));
        };

        Sort order = switch (sort == null ? "latest" : sort) {
            case "updated" -> Sort.by(Sort.Direction.DESC, "updatedAt");
            case "company" -> Sort.by(Sort.Order.asc("company.name"), Sort.Order.desc("applicationDate"));
            default -> Sort.by(Sort.Order.desc("applicationDate"), Sort.Order.desc("createdAt"));
        };
        int safeSize = Math.clamp(size, 1, 100);
        Page<Application> result = applications.findAll(spec, PageRequest.of(Math.max(page, 0), safeSize, order));

        Map<UUID, LatestEvent> latest = latestEvents(result.getContent().stream().map(Application::getId).toList());
        List<ApplicationSummary> items = result.getContent().stream().map(a -> toSummary(a, latest.get(a.getId()))).toList();
        return new PageResponse<>(items, result.getNumber(), result.getSize(), result.getTotalElements(), result.getTotalPages());
    }

    @Transactional(readOnly = true)
    public SummaryResponse summary(UUID userId) {
        Map<ApplicationStatus, Long> active = new HashMap<>();
        for (Object[] row : applications.countActiveByStatus(userId)) active.put((ApplicationStatus) row[0], (Long) row[1]);

        Map<String, Long> views = new LinkedHashMap<>();
        views.put("all", active.values().stream().mapToLong(Long::longValue).sum());
        for (View v : List.of(View.APPLIED, View.ASSESSMENT, View.INTERVIEW, View.OFFER, View.REJECTED)) {
            views.put(v.name().toLowerCase(Locale.ROOT), active.getOrDefault(ApplicationStatus.valueOf(v.name()), 0L));
        }
        views.put("archived", applications.countByUserIdAndArchivedAtIsNotNull(userId));

        long total = applications.countByUserId(userId);
        long submitted = total - applications.countByUserIdAndCurrentStatus(userId, ApplicationStatus.SAVED);
        long reached = applications.countEverReached(userId, INTERVIEW_OR_LATER);
        Instant monthStart = YearMonth.now(ZoneOffset.UTC).atDay(1).atStartOfDay(ZoneOffset.UTC).toInstant();
        Stats stats = new Stats(
            total,
            applications.countByUserIdAndApplicationDateGreaterThanEqual(userId, monthStart),
            submitted == 0 ? 0 : (int) Math.round(reached * 100.0 / submitted),
            reached,
            active.getOrDefault(ApplicationStatus.APPLIED, 0L) + active.getOrDefault(ApplicationStatus.NO_RESPONSE, 0L),
            applications.countNeedingDetails(userId));

        Map<String, Long> byPlatform = new LinkedHashMap<>();
        for (Object[] row : applications.countByPlatform(userId)) byPlatform.put(((Platform) row[0]).name(), (Long) row[1]);
        return new SummaryResponse(views, stats, byPlatform);
    }

    @Transactional(readOnly = true)
    public ApplicationDetail get(UUID userId, UUID id) {
        return toDetail(load(userId, id));
    }

    /** Duplicate check used by the extension before it saves. External job ID wins over URL. */
    @Transactional(readOnly = true)
    public LookupResponse lookup(UUID userId, Platform platform, String externalJobId, String jobUrl) {
        Optional<Application> byId = platform != null && externalJobId != null && !externalJobId.isBlank()
            ? applications.findFirstByUserIdAndPlatformAndExternalJobId(userId, platform, externalJobId.trim())
            : Optional.empty();
        if (byId.isPresent()) return new LookupResponse(summaryOf(byId.get()), "EXTERNAL_JOB_ID");
        String url = normalizeUrlOrNull(jobUrl);
        Optional<Application> byUrl = url == null ? Optional.empty() : applications.findFirstByUserIdAndJobUrlOrderByCreatedAtDesc(userId, url);
        return byUrl.map(a -> new LookupResponse(summaryOf(a), "JOB_URL")).orElse(new LookupResponse(null, null));
    }

    @Transactional(readOnly = true)
    public List<ApplicationDetail> exportAll(UUID userId) {
        return applications.findByUserIdOrderByApplicationDateDesc(userId).stream().map(this::toDetail).toList();
    }

    // ---------------------------------------------------------------- commands

    public record CreateResult(ApplicationDetail application, boolean created) {}

    @Transactional
    public CreateResult create(UUID userId, CreateApplicationRequest req, boolean allowDuplicate) {
        ApplicationStatus status = req.status() == null ? ApplicationStatus.APPLIED : req.status();
        CaptureSource source = req.captureSource() == null ? CaptureSource.MANUAL : req.captureSource();
        String externalId = blankToNull(req.externalJobId());
        String url = normalizeUrl(req.jobUrl());
        Instant appliedAt = req.applicationDate() == null ? Instant.now() : req.applicationDate();

        // The job link is the anchor: without a company/role we still save it, and read them from the link afterwards.
        boolean missingCompany = blankToNull(req.companyName()) == null;
        boolean missingTitle = blankToNull(req.jobTitle()) == null;
        if ((missingCompany || missingTitle) && url == null) {
            throw ApiException.badRequest("DETAILS_REQUIRED", "Company and job title are required unless a job link is provided");
        }

        Optional<Application> byExternalId = externalId == null ? Optional.empty()
            : applications.findFirstByUserIdAndPlatformAndExternalJobId(userId, req.platform(), externalId);
        Optional<Application> existing = byExternalId.isPresent() ? byExternalId
            : (url == null ? Optional.empty() : applications.findFirstByUserIdAndJobUrlOrderByCreatedAtDesc(userId, url));

        if (existing.isPresent()) {
            Application old = existing.get();
            // The user saved the job earlier and has now submitted it: promote the saved record.
            if (old.getCurrentStatus() == ApplicationStatus.SAVED && status == ApplicationStatus.APPLIED) {
                old.setCurrentStatus(ApplicationStatus.APPLIED);
                old.setApplicationDate(appliedAt);
                old.setCaptureSource(source);
                ApplicationEvent e = ApplicationEvent.of(old.getId(), EventType.APPLIED, eventSourceFor(source),
                    describeCapture(source, req.platform(), old.getSourceSite(), ApplicationStatus.APPLIED));
                e.setFromStatus(ApplicationStatus.SAVED);
                e.setToStatus(ApplicationStatus.APPLIED);
                e.setEventDate(appliedAt);
                events.save(e);
                applications.saveAndFlush(old);
                return new CreateResult(toDetail(old), false);
            }
            if (!allowDuplicate) {
                throw new ApiException(HttpStatus.CONFLICT, "DUPLICATE_APPLICATION",
                    "You already have this application", Map.of(
                        "existingApplicationId", old.getId(),
                        "matchedBy", byExternalId.isPresent() ? "EXTERNAL_JOB_ID" : "JOB_URL",
                        "existing", summaryOf(old)));
            }
            // Explicit re-application: the job ID is unique per user, so the new record doesn't carry it.
            if (byExternalId.isPresent()) externalId = null;
        }

        Application a = new Application();
        a.setUserId(userId);
        a.setSourceSite(siteOf(req.sourceSite(), url));
        a.setCompany(companies.findOrCreate(missingCompany
            ? firstNonNull(CompanyService.guessFromHost(a.getSourceSite()), UNKNOWN_COMPANY) : req.companyName()));
        a.setNeedsCompany(missingCompany);
        a.setJobTitle(missingTitle ? UNKNOWN_TITLE : req.jobTitle().trim());
        a.setNeedsTitle(missingTitle);
        a.setPlatform(req.platform());
        a.setJobUrl(url);
        a.setLocation(blankToNull(req.location()));
        a.setJobType(req.jobType());
        a.setJobDescription(blankToNull(req.jobDescription()));
        a.setExternalJobId(externalId);
        a.setApplicationDate(appliedAt);
        a.setCurrentStatus(status);
        a.setCaptureSource(source);
        a.setNotes(blankToNull(req.notes()));
        applications.saveAndFlush(a);

        boolean savedOnly = status == ApplicationStatus.SAVED;
        ApplicationEvent first = ApplicationEvent.of(a.getId(), savedOnly ? EventType.SAVED : EventType.APPLIED,
            eventSourceFor(source), describeCapture(source, req.platform(), a.getSourceSite(), status));
        first.setToStatus(savedOnly ? ApplicationStatus.SAVED : ApplicationStatus.APPLIED);
        first.setEventDate(appliedAt);
        events.save(first);
        if (!savedOnly && status != ApplicationStatus.APPLIED) {
            ApplicationEvent change = ApplicationEvent.of(a.getId(), EventType.STATUS_CHANGED, EventSource.USER, "Status set when adding the application");
            change.setFromStatus(ApplicationStatus.APPLIED);
            change.setToStatus(status);
            events.save(change);
        }
        if (a.needsDetails()) publisher.publishEvent(new ApplicationNeedsEnrichment(a.getId())); // handled after commit
        return new CreateResult(toDetail(a), true);
    }

    @Transactional
    public ApplicationDetail update(UUID userId, UUID id, UpdateApplicationRequest req) {
        Application a = load(userId, id);
        if (req.companyName() != null) {
            a.setCompany(companies.findOrCreate(req.companyName()));
            a.setNeedsCompany(false); // the user confirmed it
        }
        if (req.jobTitle() != null) {
            if (req.jobTitle().isBlank()) throw ApiException.badRequest("VALIDATION_FAILED", "Job title can't be empty");
            a.setJobTitle(req.jobTitle().trim());
            a.setNeedsTitle(false);
        }
        if (req.platform() != null) a.setPlatform(req.platform());
        if (req.jobUrl() != null) {
            a.setJobUrl(normalizeUrl(req.jobUrl()));
            a.setSourceSite(siteOf(null, a.getJobUrl()));
        }
        if (req.location() != null) a.setLocation(blankToNull(req.location()));
        if (req.jobType() != null) a.setJobType(req.jobType());
        if (req.jobDescription() != null) a.setJobDescription(blankToNull(req.jobDescription()));
        if (req.externalJobId() != null) a.setExternalJobId(blankToNull(req.externalJobId()));
        if (req.applicationDate() != null) a.setApplicationDate(req.applicationDate());
        if (req.notes() != null) a.setNotes(blankToNull(req.notes()));
        applications.saveAndFlush(a);
        return toDetail(a);
    }

    @Transactional
    public ApplicationDetail changeStatus(UUID userId, UUID id, StatusChangeRequest req) {
        Application a = load(userId, id);
        ApplicationStatus from = a.getCurrentStatus();
        if (from != req.status()) {
            a.setCurrentStatus(req.status());
            ApplicationEvent e = ApplicationEvent.of(a.getId(), EventType.STATUS_CHANGED, EventSource.USER,
                blankToNull(req.note()) != null ? req.note().trim() : "Status changed");
            e.setFromStatus(from);
            e.setToStatus(req.status());
            events.save(e);
            applications.saveAndFlush(a);
        }
        return toDetail(a);
    }

    @Transactional
    public ApplicationDetail addEvent(UUID userId, UUID id, AddEventRequest req) {
        Application a = load(userId, id);
        ApplicationEvent e = ApplicationEvent.of(a.getId(), EventType.NOTE, EventSource.USER, req.description().trim());
        if (req.eventDate() != null) e.setEventDate(req.eventDate());
        events.save(e);
        a.setUpdatedAt(Instant.now());
        return toDetail(a);
    }

    @Transactional
    public ApplicationDetail setArchived(UUID userId, UUID id, boolean archived) {
        Application a = load(userId, id);
        if ((a.getArchivedAt() != null) != archived) {
            a.setArchivedAt(archived ? Instant.now() : null);
            events.save(ApplicationEvent.of(a.getId(), archived ? EventType.ARCHIVED : EventType.UNARCHIVED, EventSource.USER,
                archived ? "Archived" : "Restored from archive"));
            applications.saveAndFlush(a);
        }
        return toDetail(a);
    }

    @Transactional
    public void delete(UUID userId, UUID id) {
        applications.delete(load(userId, id)); // events cascade in the database
    }

    // ---------------------------------------------------------------- mapping & helpers

    private Application load(UUID userId, UUID id) {
        return applications.findByIdAndUserId(id, userId).orElseThrow(() -> ApiException.notFound("Application"));
    }

    private Map<UUID, LatestEvent> latestEvents(List<UUID> ids) {
        if (ids.isEmpty()) return Map.of();
        Map<UUID, LatestEvent> out = new HashMap<>();
        for (ApplicationEvent e : events.findNewestFirstForApplications(ids)) {
            out.putIfAbsent(e.getApplicationId(), new LatestEvent(e.getEventDescription(), e.getEventDate()));
        }
        return out;
    }

    private ApplicationSummary summaryOf(Application a) {
        return toSummary(a, latestEvents(List.of(a.getId())).get(a.getId()));
    }

    private static ApplicationSummary toSummary(Application a, LatestEvent latest) {
        return new ApplicationSummary(a.getId(), a.getCompany().getName(), a.getJobTitle(), a.getPlatform(), a.getSourceSite(), a.getLocation(),
            a.getJobType(), a.getCurrentStatus(), a.getApplicationDate(), a.getUpdatedAt(), a.getCaptureSource(),
            a.getArchivedAt() != null, a.getJobUrl(), latest, a.needsDetails());
    }

    private ApplicationDetail toDetail(Application a) {
        List<EventDto> timeline = events.findByApplicationIdOrderByEventDateAscCreatedAtAsc(a.getId()).stream()
            .map(e -> new EventDto(e.getId(), e.getEventType(), e.getEventSource(), e.getEventDescription(), e.getFromStatus(),
                e.getToStatus(), e.getEventDate(), e.getConfidenceScore(), e.getCreatedAt()))
            .toList();
        return new ApplicationDetail(a.getId(), a.getCompany().getName(), a.getJobTitle(), a.getPlatform(), a.getSourceSite(), a.getJobUrl(),
            a.getLocation(), a.getJobType(), a.getJobDescription(), a.getExternalJobId(), a.getApplicationDate(),
            a.getCurrentStatus(), a.getCaptureSource(), a.getNotes(), a.getArchivedAt() != null, a.getCreatedAt(),
            a.getUpdatedAt(), a.isNeedsCompany(), a.isNeedsTitle(), timeline);
    }

    private static EventSource eventSourceFor(CaptureSource source) {
        return source == CaptureSource.MANUAL ? EventSource.USER : EventSource.EXTENSION;
    }

    private static String describeCapture(CaptureSource source, Platform platform, String site, ApplicationStatus status) {
        String where = (platform == Platform.CAREER_PAGE || platform == Platform.OTHER) && site != null ? site : platformLabel(platform);
        if (status == ApplicationStatus.SAVED) {
            return source == CaptureSource.MANUAL ? "Saved to apply later" : "Saved from the extension on " + where;
        }
        return switch (source) {
            case EXTENSION_AUTO -> "Application submitted on " + where + " (captured automatically)";
            case EXTENSION_MANUAL -> "Application saved from the extension on " + where;
            case MANUAL -> "Application added manually";
        };
    }

    static String platformLabel(Platform p) {
        return switch (p) {
            case LINKEDIN -> "LinkedIn";
            case NAUKRI -> "Naukri";
            case INDEED -> "Indeed";
            case WELLFOUND -> "Wellfound";
            case INSTAHYRE -> "Instahyre";
            case CUTSHORT -> "Cutshort";
            case GLASSDOOR -> "Glassdoor";
            case INTERNSHALA -> "Internshala";
            case FOUNDIT -> "Foundit";
            case UNSTOP -> "Unstop";
            case HIRIST -> "Hirist";
            case IIMJOBS -> "iimjobs";
            case APNA -> "Apna";
            case CAREER_PAGE -> "a company career page";
            case OTHER -> "another site";
        };
    }

    /** "https://www.Careers.Acme.com/jobs/1" -> "careers.acme.com"; an explicit site wins over the URL. */
    static String siteOf(String explicit, String url) {
        String raw = blankToNull(explicit);
        if (raw == null && url != null) {
            try {
                raw = new URI(url).getHost();
            } catch (URISyntaxException e) {
                raw = null;
            }
        }
        if (raw == null) return null;
        String host = raw.toLowerCase(Locale.ROOT).replaceFirst("^[a-z]+://", "").replaceFirst("[/:?#].*$", "").replaceFirst("^www\\.", "");
        return host.isEmpty() ? null : host.substring(0, Math.min(host.length(), 255));
    }

    private static String blankToNull(String s) {
        return s == null || s.isBlank() ? null : s.trim();
    }

    /** For lookups: an unusable link just means "no match" instead of an error. */
    static String normalizeUrlOrNull(String raw) {
        try {
            return normalizeUrl(raw);
        } catch (ApiException e) {
            return null;
        }
    }

    /**
     * Drops the fragment and tracking parameters so the same posting always yields the same URL.
     * Only http(s) links are accepted: the dashboard renders this as a clickable link, so "javascript:" or "data:" URLs
     * must never be stored.
     */
    static String normalizeUrl(String raw) {
        String s = blankToNull(raw);
        if (s == null) return null;
        try {
            URI uri = new URI(s);
            String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
            if (!(scheme.equals("http") || scheme.equals("https")) || uri.getHost() == null) {
                throw ApiException.badRequest("INVALID_URL", "The job link must be a web address starting with http:// or https://");
            }
            String query = uri.getRawQuery() == null ? null : Arrays.stream(uri.getRawQuery().split("&"))
                .filter(p -> !p.isEmpty())
                .filter(p -> {
                    String key = p.split("=", 2)[0].toLowerCase(Locale.ROOT);
                    return !key.startsWith("utm_") && !TRACKING_PARAMS.contains(key);
                })
                .collect(Collectors.joining("&"));
            String path = uri.getRawPath() == null || uri.getRawPath().isEmpty() ? "/" : uri.getRawPath();
            if (path.length() > 1 && path.endsWith("/")) path = path.substring(0, path.length() - 1);
            return uri.getScheme().toLowerCase(Locale.ROOT) + "://" + uri.getRawAuthority().toLowerCase(Locale.ROOT) + path
                + (query == null || query.isEmpty() ? "" : "?" + query);
        } catch (URISyntaxException e) {
            throw ApiException.badRequest("INVALID_URL", "The job link isn't a valid web address");
        }
    }
}
