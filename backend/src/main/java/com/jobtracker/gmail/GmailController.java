package com.jobtracker.gmail;

import java.net.URI;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.auth.CurrentUser;
import com.jobtracker.common.ApiException;
import com.jobtracker.config.AppProperties;
import com.jobtracker.security.RateLimiter;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;

@RestController
@RequestMapping("/api/v1/gmail")
public class GmailController {

    private static final Logger log = LoggerFactory.getLogger(GmailController.class);

    public record ConfirmRequest(@NotNull UUID applicationId, ApplicationStatus status) {}

    private final GmailConnectionService connection;
    private final GmailSyncService sync;
    private final GmailReviewService review;
    private final RateLimiter limiter;
    private final String frontendUrl;

    public GmailController(GmailConnectionService connection, GmailSyncService sync, GmailReviewService review, RateLimiter limiter,
                           AppProperties props) {
        this.connection = connection;
        this.sync = sync;
        this.review = review;
        this.limiter = limiter;
        this.frontendUrl = props.frontendUrl().replaceAll("/+$", "");
    }

    @GetMapping("/status")
    public GmailConnectionService.Status status(@AuthenticationPrincipal Jwt jwt) {
        return connection.status(CurrentUser.id(jwt));
    }

    /** Returns the Google consent-screen address; the dashboard sends the browser there. */
    @PostMapping("/connect")
    public Map<String, String> connect(@AuthenticationPrincipal Jwt jwt) {
        UUID userId = CurrentUser.id(jwt);
        limiter.consume("gmail-connect:" + userId, 10, Duration.ofHours(1));
        return Map.of("url", connection.authorizationUrl(userId));
    }

    /**
     * Google sends the browser here after the consent screen (so there is no bearer token; the signed state identifies the
     * user). It then bounces back to the dashboard with ?gmail=connected | denied | error.
     */
    @GetMapping("/callback")
    public ResponseEntity<Void> callback(@RequestParam(required = false) String code, @RequestParam(required = false) String state,
                                         @RequestParam(required = false) String error) {
        String result;
        if (error != null || code == null || state == null) {
            result = "denied";
        } else {
            try {
                connection.complete(code, state);
                result = "connected";
            } catch (ApiException e) {
                log.warn("Gmail connect failed: {}", e.getCode());
                result = "error";
            } catch (RuntimeException e) {
                log.warn("Gmail connect failed: {}", e.toString());
                result = "error";
            }
        }
        return ResponseEntity.status(HttpStatus.FOUND).header(HttpHeaders.LOCATION, URI.create(frontendUrl + "/settings?gmail=" + result).toString()).build();
    }

    @PostMapping("/sync")
    public GmailSyncService.Summary sync(@AuthenticationPrincipal Jwt jwt) {
        UUID userId = CurrentUser.id(jwt);
        limiter.consume("gmail-sync:" + userId, 12, Duration.ofHours(1));
        return sync.sync(userId);
    }

    @DeleteMapping
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void disconnect(@AuthenticationPrincipal Jwt jwt) {
        connection.disconnect(CurrentUser.id(jwt));
    }

    /** state=review (default): emails waiting for the user. state=all: everything job-related that was read. */
    @GetMapping("/emails")
    public List<GmailReviewService.EmailItem> emails(@AuthenticationPrincipal Jwt jwt, @RequestParam(defaultValue = "review") String state) {
        return review.list(CurrentUser.id(jwt), !"all".equalsIgnoreCase(state));
    }

    @PostMapping("/emails/{id}/confirm")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void confirm(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id, @Valid @RequestBody ConfirmRequest req) {
        review.confirm(CurrentUser.id(jwt), id, req.applicationId(), req.status());
    }

    @PostMapping("/emails/{id}/dismiss")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void dismiss(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        review.dismiss(CurrentUser.id(jwt), id);
    }
}
