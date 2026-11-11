package com.jobtracker.application;

import java.time.LocalDate;
import java.util.UUID;

import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.jobtracker.application.ApplicationDtos.AddEventRequest;
import com.jobtracker.application.ApplicationDtos.ApplicationDetail;
import com.jobtracker.application.ApplicationDtos.ApplicationSummary;
import com.jobtracker.application.ApplicationDtos.CreateApplicationRequest;
import com.jobtracker.application.ApplicationDtos.EnrichResponse;
import com.jobtracker.enrichment.EnrichmentService;
import com.jobtracker.application.ApplicationDtos.LookupResponse;
import com.jobtracker.application.ApplicationDtos.PageResponse;
import com.jobtracker.application.ApplicationDtos.StatusChangeRequest;
import com.jobtracker.application.ApplicationDtos.SummaryResponse;
import com.jobtracker.application.ApplicationDtos.UpdateApplicationRequest;
import com.jobtracker.application.Enums.Platform;
import com.jobtracker.application.Enums.View;
import com.jobtracker.auth.CurrentUser;

import jakarta.validation.Valid;

@RestController
@RequestMapping("/api/v1/applications")
public class ApplicationController {

    private final ApplicationService service;
    private final EnrichmentService enrichment;

    public ApplicationController(ApplicationService service, EnrichmentService enrichment) {
        this.service = service;
        this.enrichment = enrichment;
    }

    /** "Try again": reads the company / role from the job link for an application that still needs them. */
    @PostMapping("/{id}/enrich")
    public EnrichResponse enrich(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        UUID userId = CurrentUser.id(jwt);
        service.get(userId, id); // 404 unless it belongs to this user
        EnrichmentService.Outcome outcome = enrichment.enrich(id);
        return new EnrichResponse(service.get(userId, id), outcome.name());
    }

    /** Dashboard list. view = all|applied|assessment|interview|offer|rejected|archived; sort = latest|updated|company. */
    @GetMapping
    public PageResponse<ApplicationSummary> list(@AuthenticationPrincipal Jwt jwt,
            @RequestParam(defaultValue = "ALL") View view,
            @RequestParam(required = false) String q,
            @RequestParam(required = false) Platform platform,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(defaultValue = "latest") String sort,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "25") int size) {
        return service.list(CurrentUser.id(jwt), view, q, platform, from, to, sort, page, size);
    }

    /** Tab counts and headline stats for the dashboard. */
    @GetMapping("/summary")
    public SummaryResponse summary(@AuthenticationPrincipal Jwt jwt) {
        return service.summary(CurrentUser.id(jwt));
    }

    /** Used by the extension to warn about duplicates before saving. */
    @GetMapping("/lookup")
    public LookupResponse lookup(@AuthenticationPrincipal Jwt jwt,
            @RequestParam(required = false) Platform platform,
            @RequestParam(required = false) String externalJobId,
            @RequestParam(required = false) String jobUrl) {
        return service.lookup(CurrentUser.id(jwt), platform, externalJobId, jobUrl);
    }

    /**
     * Creates an application. 201 when created; 200 when an existing SAVED record was promoted to APPLIED;
     * 409 DUPLICATE_APPLICATION when it already exists (pass allowDuplicate=true for a genuine re-application).
     */
    @PostMapping
    public ResponseEntity<ApplicationDetail> create(@AuthenticationPrincipal Jwt jwt,
            @Valid @RequestBody CreateApplicationRequest req,
            @RequestParam(defaultValue = "false") boolean allowDuplicate) {
        ApplicationService.CreateResult result;
        try {
            result = service.create(CurrentUser.id(jwt), req, allowDuplicate);
        } catch (DataIntegrityViolationException raced) {
            // Two saves of the same job arrived together (e.g. two tabs, or a retry): the unique index stopped the second.
            // Running it again finds the first and answers DUPLICATE_APPLICATION like any other repeat.
            result = service.create(CurrentUser.id(jwt), req, allowDuplicate);
        }
        return ResponseEntity.status(result.created() ? HttpStatus.CREATED : HttpStatus.OK).body(result.application());
    }

    @GetMapping("/{id}")
    public ApplicationDetail get(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return service.get(CurrentUser.id(jwt), id);
    }

    @PatchMapping("/{id}")
    public ApplicationDetail update(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
            @Valid @RequestBody UpdateApplicationRequest req) {
        return service.update(CurrentUser.id(jwt), id, req);
    }

    @PatchMapping("/{id}/status")
    public ApplicationDetail changeStatus(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
            @Valid @RequestBody StatusChangeRequest req) {
        return service.changeStatus(CurrentUser.id(jwt), id, req);
    }

    @PostMapping("/{id}/events")
    @ResponseStatus(HttpStatus.CREATED)
    public ApplicationDetail addEvent(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
            @Valid @RequestBody AddEventRequest req) {
        return service.addEvent(CurrentUser.id(jwt), id, req);
    }

    @PostMapping("/{id}/archive")
    public ApplicationDetail archive(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return service.setArchived(CurrentUser.id(jwt), id, true);
    }

    @PostMapping("/{id}/unarchive")
    public ApplicationDetail unarchive(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return service.setArchived(CurrentUser.id(jwt), id, false);
    }

    @DeleteMapping("/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void delete(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        service.delete(CurrentUser.id(jwt), id);
    }
}
