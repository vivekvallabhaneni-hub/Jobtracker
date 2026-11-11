package com.jobtracker.enrichment;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import com.jobtracker.application.Application;
import com.jobtracker.application.ApplicationEvent;
import com.jobtracker.application.ApplicationEventRepository;
import com.jobtracker.application.ApplicationRepository;
import com.jobtracker.application.Enums.EventSource;
import com.jobtracker.application.Enums.EventType;
import com.jobtracker.company.CompanyService;

/**
 * Fills in the company / role of applications that were saved from a job link only, by reading the link.
 * Sites that need a login (LinkedIn, for example) can't be read by a server; those stay flagged "needs details"
 * for the user (or, later, a matching Gmail message) to complete.
 */
@Service
public class EnrichmentService {

    public enum Outcome { UPDATED, NOTHING_FOUND, LOGIN_REQUIRED, BLOCKED, FETCH_FAILED, NOT_NEEDED, TOO_MANY_ATTEMPTS }

    static final int MAX_ATTEMPTS = 5;
    private static final Logger log = LoggerFactory.getLogger(EnrichmentService.class);
    private static final Pattern LOGIN_URL = Pattern.compile("(?i)/(login|signin|sign-in|authwall|uas/login|checkpoint|auth)(/|\\?|$)");

    private final ApplicationRepository applications;
    private final ApplicationEventRepository events;
    private final CompanyService companies;
    private final PageFetcher fetcher;
    private final JobPageExtractor extractor;
    private final TransactionTemplate tx;

    public EnrichmentService(ApplicationRepository applications, ApplicationEventRepository events, CompanyService companies,
                             PageFetcher fetcher, JobPageExtractor extractor, PlatformTransactionManager txManager) {
        this.applications = applications;
        this.events = events;
        this.companies = companies;
        this.fetcher = fetcher;
        this.extractor = extractor;
        // Always a fresh transaction: when triggered after the saving transaction commits, that one can no longer be joined.
        this.tx = new TransactionTemplate(txManager);
        this.tx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
    }

    private record Snapshot(String url) {}

    /** Safe to call repeatedly and concurrently. The network fetch happens outside any database transaction. */
    public Outcome enrich(UUID applicationId) {
        Object claimed = tx.execute(status -> {
            Application a = applications.findByIdForUpdate(applicationId).orElse(null);
            if (a == null || !a.needsDetails() || a.getJobUrl() == null) return Outcome.NOT_NEEDED;
            if (a.getEnrichmentAttempts() >= MAX_ATTEMPTS) return Outcome.TOO_MANY_ATTEMPTS;
            a.setEnrichmentAttempts(a.getEnrichmentAttempts() + 1);
            a.setEnrichmentAttemptedAt(Instant.now());
            return new Snapshot(a.getJobUrl());
        });
        if (claimed instanceof Outcome early) return early;
        String url = ((Snapshot) claimed).url();

        PageFetcher.FetchedPage page;
        try {
            page = fetcher.fetch(url);
        } catch (PageFetcher.UnsafeUrlException e) {
            log.info("Enrichment skipped for {}: {}", applicationId, e.getMessage());
            return Outcome.BLOCKED;
        } catch (Exception e) {
            log.info("Enrichment fetch failed for {}: {}", applicationId, e.toString());
            if (e instanceof InterruptedException) Thread.currentThread().interrupt();
            return Outcome.FETCH_FAILED;
        }

        if (page.status() == 401 || page.status() == 403 || page.status() == 999 || page.status() == 429
            || (page.finalUrl() != null && LOGIN_URL.matcher(page.finalUrl()).find())) {
            return Outcome.LOGIN_REQUIRED;
        }
        if (page.status() >= 400 || page.document() == null) return Outcome.FETCH_FAILED;

        JobPageExtractor.Extracted found = extractor.extract(page.document(), page.finalUrl());
        if (found.isEmpty()) return Outcome.NOTHING_FOUND;
        if (looksLikeLoginPage(page.document().title(), found)) return Outcome.LOGIN_REQUIRED;

        Outcome result = tx.execute(status -> apply(applicationId, found));
        return result == null ? Outcome.NOTHING_FOUND : result;
    }

    private Outcome apply(UUID applicationId, JobPageExtractor.Extracted found) {
        Application a = applications.findByIdForUpdate(applicationId).orElse(null);
        if (a == null) return Outcome.NOT_NEEDED;
        List<String> filled = new ArrayList<>();

        if (a.isNeedsCompany() && found.company() != null) {
            a.setCompany(companies.findOrCreate(found.company()));
            a.setNeedsCompany(false);
            filled.add("company “" + found.company() + "”");
        }
        if (a.isNeedsTitle() && found.title() != null) {
            a.setJobTitle(found.title());
            a.setNeedsTitle(false);
            filled.add("role “" + found.title() + "”");
        }
        if (a.getLocation() == null && found.location() != null) a.setLocation(found.location());
        if (a.getJobType() == null && found.jobType() != null) a.setJobType(found.jobType());
        if (a.getJobDescription() == null && found.description() != null) a.setJobDescription(found.description());

        if (filled.isEmpty()) {
            applications.save(a);
            return Outcome.NOTHING_FOUND;
        }
        events.save(ApplicationEvent.of(a.getId(), EventType.DETAILS_UPDATED, EventSource.SYSTEM,
            "Read from the job link: " + String.join(" and ", filled)));
        applications.save(a);
        return Outcome.UPDATED;
    }

    /** Some login walls return 200 with a generic title; don't trust a "role" taken from one. */
    private static boolean looksLikeLoginPage(String pageTitle, JobPageExtractor.Extracted found) {
        String t = pageTitle == null ? "" : pageTitle.toLowerCase(Locale.ROOT);
        boolean loginTitle = t.startsWith("sign in") || t.startsWith("log in") || t.startsWith("login") || t.contains("authwall");
        return loginTitle && found.description() == null;
    }
}
