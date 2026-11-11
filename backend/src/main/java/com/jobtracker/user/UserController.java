package com.jobtracker.user;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.jobtracker.application.ApplicationDtos.ApplicationDetail;
import com.jobtracker.application.ApplicationService;
import com.jobtracker.auth.AuthDtos.AuthResponse;
import com.jobtracker.auth.CurrentUser;
import com.jobtracker.auth.TokenService;
import com.jobtracker.common.ApiException;
import com.jobtracker.mail.AuthEmails;
import com.jobtracker.mail.Mailer;
import com.jobtracker.security.AuditService;
import com.jobtracker.security.PasswordPolicy;
import com.jobtracker.security.RateLimiter;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** The signed-in user's profile, password, sessions, security activity, data export and account deletion. */
@RestController
@RequestMapping("/api/v1/me")
public class UserController {

    private static final Logger log = LoggerFactory.getLogger(UserController.class);

    private final UserRepository users;
    private final PasswordEncoder passwordEncoder;
    private final ApplicationService applications;
    private final TokenService tokens;
    private final AuditService audit;
    private final RateLimiter limiter;
    private final Mailer mailer;
    private final AuthEmails emails;

    public UserController(UserRepository users, PasswordEncoder passwordEncoder, ApplicationService applications, TokenService tokens,
                          AuditService audit, RateLimiter limiter, Mailer mailer, AuthEmails emails) {
        this.users = users;
        this.passwordEncoder = passwordEncoder;
        this.applications = applications;
        this.tokens = tokens;
        this.audit = audit;
        this.limiter = limiter;
        this.mailer = mailer;
        this.emails = emails;
    }

    public record UpdateProfileRequest(@Size(max = 255) String name, @Size(max = 2048) String profileImage) {}

    public record ChangePasswordRequest(@Size(max = 200) String currentPassword, @NotBlank @Size(max = 200) String newPassword) {}

    public record ExportResponse(Instant exportedAt, UserDto user, List<ApplicationDetail> applications) {}

    @GetMapping
    @Transactional(readOnly = true)
    public UserDto me(@AuthenticationPrincipal Jwt jwt) {
        return UserDto.from(load(jwt));
    }

    @PatchMapping
    @Transactional
    public UserDto update(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody UpdateProfileRequest req) {
        User u = load(jwt);
        if (req.name() != null && !req.name().isBlank()) u.setName(req.name().trim());
        if (req.profileImage() != null) u.setProfileImage(safeImageUrl(req.profileImage()));
        return UserDto.from(users.saveAndFlush(u));
    }

    /**
     * Change password (Google-only accounts may set a first one without a current password). All other sessions are
     * cancelled; the caller gets a fresh token so they stay signed in, and an email tells the owner it happened.
     */
    @PostMapping("/password")
    @Transactional
    public AuthResponse changePassword(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody ChangePasswordRequest req) {
        User u = load(jwt);
        if (u.getPasswordHash() != null) {
            limiter.assertBelow("pwchange:" + u.getId(), 5, Duration.ofMinutes(15)); // can't be used to guess the current password
            if (req.currentPassword() == null || !passwordEncoder.matches(req.currentPassword(), u.getPasswordHash())) {
                limiter.record("pwchange:" + u.getId(), Duration.ofMinutes(15));
                throw new ApiException(HttpStatus.BAD_REQUEST, "WRONG_PASSWORD", "Current password is incorrect");
            }
        }
        PasswordPolicy.validate(req.newPassword(), u.getEmail(), u.getName());
        u.setPasswordHash(passwordEncoder.encode(req.newPassword()));
        u.setTokenVersion(u.getTokenVersion() + 1);
        users.saveAndFlush(u);
        audit.record(u.getId(), AuditService.PASSWORD_CHANGED);
        try {
            AuthEmails.Message m = emails.passwordChanged(u.getName());
            mailer.send(u.getEmail(), m.subject(), m.body());
        } catch (RuntimeException e) {
            log.error("Could not send password-changed email: {}", e.toString());
        }
        TokenService.IssuedToken token = tokens.issue(u);
        return new AuthResponse(token.value(), token.expiresAt(), UserDto.from(u));
    }

    /** "Log out everywhere": cancels every token, including this one and the extension's. */
    @PostMapping("/sessions/revoke")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    @Transactional
    public void revokeSessions(@AuthenticationPrincipal Jwt jwt) {
        User u = load(jwt);
        u.setTokenVersion(u.getTokenVersion() + 1);
        audit.record(u.getId(), AuditService.SESSIONS_REVOKED);
    }

    public record SecurityEvent(UUID id, String type, String ip, String device, Instant at) {}

    /** The account owner's recent security activity ("was that me?"). */
    @GetMapping("/security-events")
    public List<SecurityEvent> securityEvents(@AuthenticationPrincipal Jwt jwt) {
        return audit.recent(CurrentUser.id(jwt)).stream()
            .map(e -> new SecurityEvent(e.id(), e.type(), e.ip(), e.device(), e.at())).toList();
    }

    /** Download everything we store about the user (PRD: data export). */
    @GetMapping("/export")
    public ResponseEntity<ExportResponse> export(@AuthenticationPrincipal Jwt jwt) {
        UUID id = CurrentUser.id(jwt);
        User u = users.findById(id).orElseThrow(() -> ApiException.notFound("User"));
        audit.record(id, AuditService.DATA_EXPORTED);
        return ResponseEntity.ok()
            .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"job-tracker-export.json\"")
            .body(new ExportResponse(Instant.now(), UserDto.from(u), applications.exportAll(id)));
    }

    /** Permanently deletes the account; applications, events, tokens and security events cascade in the database. */
    @DeleteMapping
    @Transactional
    public ResponseEntity<Map<String, String>> delete(@AuthenticationPrincipal Jwt jwt) {
        User u = load(jwt);
        users.delete(u);
        LoggerFactory.getLogger("audit").info("account_deleted userId={}", u.getId());
        return ResponseEntity.ok(Map.of("status", "deleted"));
    }

    /** Only web addresses may be stored as a picture, never javascript:/data: URLs. */
    private static String safeImageUrl(String raw) {
        String v = raw.trim();
        if (v.isEmpty()) return null;
        if (!v.regionMatches(true, 0, "https://", 0, 8)) throw ApiException.badRequest("INVALID_URL", "Profile picture must be an https:// link");
        return v;
    }

    private User load(Jwt jwt) {
        return users.findById(CurrentUser.id(jwt))
            .orElseThrow(() -> new ApiException(HttpStatus.UNAUTHORIZED, "ACCOUNT_NOT_FOUND", "This account no longer exists"));
    }
}
