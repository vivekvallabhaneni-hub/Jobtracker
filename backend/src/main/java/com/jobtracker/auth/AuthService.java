package com.jobtracker.auth;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Locale;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.jobtracker.auth.AuthDtos.AuthResponse;
import com.jobtracker.auth.AuthDtos.SignupRequest;
import com.jobtracker.common.ApiException;
import com.jobtracker.config.AppProperties;
import com.jobtracker.mail.AuthEmails;
import com.jobtracker.mail.Mailer;
import com.jobtracker.security.AuditService;
import com.jobtracker.security.PasswordPolicy;
import com.jobtracker.security.RateLimiter;
import com.jobtracker.security.RequestInfo;
import com.jobtracker.user.User;
import com.jobtracker.user.UserDto;
import com.jobtracker.user.UserRepository;

/**
 * Account lifecycle: signup with email verification, login with lockout, Google sign-in, password reset.
 * Design rules: responses never reveal whether an email has an account; secrets are stored only as hashes;
 * every credential change cancels existing sessions (token version).
 */
@Service
public class AuthService {

    private static final Logger log = LoggerFactory.getLogger(AuthService.class);
    private static final Duration VERIFY_TOKEN_TTL = Duration.ofHours(24);
    private static final Duration RESET_TOKEN_TTL = Duration.ofMinutes(30);
    private static final SecureRandom RANDOM = new SecureRandom();

    // Login: 5 wrong passwords for one email (or 30 from one address) in 15 minutes locks further attempts until the window passes.
    private static final int LOGIN_MAX_PER_EMAIL = 5;
    private static final int LOGIN_MAX_PER_IP = 30;
    private static final Duration LOGIN_WINDOW = Duration.ofMinutes(15);

    private final UserRepository users;
    private final PasswordResetTokenRepository resetTokens;
    private final EmailVerificationTokenRepository verifyTokens;
    private final PasswordEncoder passwordEncoder;
    private final TokenService tokenService;
    private final GoogleTokenVerifier googleVerifier;
    private final Mailer mailer;
    private final AuthEmails emails;
    private final RateLimiter limiter;
    private final AuditService audit;
    /** Used to spend the same time on unknown emails as on wrong passwords. */
    private final String dummyHash;

    public AuthService(UserRepository users, PasswordResetTokenRepository resetTokens, EmailVerificationTokenRepository verifyTokens,
                       PasswordEncoder passwordEncoder, TokenService tokenService, GoogleTokenVerifier googleVerifier,
                       Mailer mailer, AuthEmails emails, RateLimiter limiter, AuditService audit, AppProperties props) {
        this.users = users;
        this.resetTokens = resetTokens;
        this.verifyTokens = verifyTokens;
        this.passwordEncoder = passwordEncoder;
        this.tokenService = tokenService;
        this.googleVerifier = googleVerifier;
        this.mailer = mailer;
        this.emails = emails;
        this.limiter = limiter;
        this.audit = audit;
        this.dummyHash = passwordEncoder.encode("timing-equaliser-not-a-password");
    }

    // ---------------------------------------------------------------- signup & email verification

    /**
     * Always completes the same way (the controller answers 202). New email: account created + verification mail.
     * Existing verified account: a "you already have an account" mail instead. Existing UNVERIFIED account: it is
     * overwritten with the latest signup, so nobody can pre-register someone else's address with a password they know.
     */
    @Transactional
    public void signup(SignupRequest req) {
        limiter.consume("signup:ip:" + RequestInfo.ip(), 10, Duration.ofHours(1));
        String email = normalizeEmail(req.email());
        PasswordPolicy.validate(req.password(), email, req.name());
        String hash = passwordEncoder.encode(req.password()); // always computed, so timing doesn't reveal existing accounts

        User existing = users.findByEmailIgnoreCase(email).orElse(null);
        if (existing != null && existing.isEmailVerified()) {
            sendAlreadyRegistered(existing);
            return;
        }
        User user = existing != null ? existing : new User();
        user.setEmail(email);
        user.setName(req.name().trim());
        user.setPasswordHash(hash);
        if (existing != null) user.setTokenVersion(user.getTokenVersion() + 1);
        users.saveAndFlush(user);
        if (existing == null) audit.record(user.getId(), AuditService.SIGNUP);
        sendVerification(user);
    }

    @Transactional
    public void verifyEmail(String token) {
        limiter.consume("verify:ip:" + RequestInfo.ip(), 30, Duration.ofHours(1));
        EmailVerificationToken t = verifyTokens.findByTokenHash(sha256(token))
            .filter(x -> x.getUsedAt() == null && x.getExpiresAt().isAfter(Instant.now()))
            .orElseThrow(() -> ApiException.badRequest("INVALID_VERIFICATION_TOKEN", "This confirmation link is invalid or has expired"));
        User user = users.findById(t.getUserId()).orElseThrow(() -> ApiException.notFound("User"));
        user.setEmailVerified(true);
        verifyTokens.invalidateAllForUser(user.getId());
        audit.record(user.getId(), AuditService.EMAIL_VERIFIED);
    }

    /** Same answer whether or not the address exists. */
    @Transactional
    public void resendVerification(String rawEmail) {
        limiter.consume("resend:ip:" + RequestInfo.ip(), 10, Duration.ofHours(1));
        users.findByEmailIgnoreCase(normalizeEmail(rawEmail))
            .filter(u -> !u.isEmailVerified())
            .ifPresent(this::sendVerification);
    }

    private void sendVerification(User user) {
        // at most 5 emails per address per hour, silently, so the endpoint can't be used to flood someone's inbox
        if (!limiter.tryConsume("mail:" + user.getEmail(), 5, Duration.ofHours(1))) return;
        verifyTokens.invalidateAllForUser(user.getId());
        String token = newToken();
        EmailVerificationToken t = new EmailVerificationToken();
        t.setUserId(user.getId());
        t.setTokenHash(sha256(token));
        t.setExpiresAt(Instant.now().plus(VERIFY_TOKEN_TTL));
        verifyTokens.save(t);
        AuthEmails.Message m = emails.verifyEmail(user.getName(), token);
        deliver(user.getEmail(), m);
    }

    private void sendAlreadyRegistered(User user) {
        if (!limiter.tryConsume("mail:" + user.getEmail(), 5, Duration.ofHours(1))) return;
        deliver(user.getEmail(), emails.alreadyRegistered(user.getName()));
    }

    // ---------------------------------------------------------------- login

    @Transactional(readOnly = true)
    public AuthResponse login(String rawEmail, String password) {
        String email = normalizeEmail(rawEmail);
        String ip = RequestInfo.ip();
        limiter.assertBelow("login:email:" + email, LOGIN_MAX_PER_EMAIL, LOGIN_WINDOW);
        limiter.assertBelow("login:ip:" + ip, LOGIN_MAX_PER_IP, LOGIN_WINDOW);

        User user = users.findByEmailIgnoreCase(email).orElse(null);
        String hash = user != null && user.getPasswordHash() != null ? user.getPasswordHash() : dummyHash;
        boolean ok = passwordEncoder.matches(password, hash) && user != null && user.getPasswordHash() != null;
        if (!ok) {
            limiter.record("login:email:" + email, LOGIN_WINDOW);
            limiter.record("login:ip:" + ip, LOGIN_WINDOW);
            if (user != null) audit.recordDetached(user.getId(), AuditService.LOGIN_FAILED);
            throw new ApiException(HttpStatus.UNAUTHORIZED, "INVALID_CREDENTIALS", "Email or password is incorrect");
        }
        // Only someone who knows the password learns that the email is still unconfirmed.
        if (!user.isEmailVerified()) {
            throw new ApiException(HttpStatus.FORBIDDEN, "EMAIL_NOT_VERIFIED", "Confirm your email address first. Check your inbox for the link.");
        }
        limiter.clear("login:email:" + email);
        audit.recordDetached(user.getId(), AuditService.LOGIN);
        return respond(user);
    }

    @Transactional
    public AuthResponse loginWithGoogle(String idToken) {
        limiter.consume("google:ip:" + RequestInfo.ip(), 30, Duration.ofMinutes(15));
        GoogleTokenVerifier.GoogleUser g = googleVerifier.verify(idToken);
        if (!g.emailVerified() || g.email() == null) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "EMAIL_NOT_VERIFIED", "Your Google account's email address isn't verified");
        }
        User user = users.findByGoogleSub(g.sub()).orElse(null);
        if (user == null) {
            user = users.findByEmailIgnoreCase(g.email()).orElse(null);
            if (user != null) {
                // Linking Google to an account whose email was never confirmed: drop any password set at signup
                // (it may belong to someone who pre-registered this address).
                if (!user.isEmailVerified()) {
                    user.setPasswordHash(null);
                    user.setTokenVersion(user.getTokenVersion() + 1);
                }
                user.setGoogleSub(g.sub());
            }
        }
        if (user == null) {
            user = new User();
            user.setEmail(normalizeEmail(g.email()));
            user.setName(g.name());
            user.setGoogleSub(g.sub());
        }
        user.setEmailVerified(true); // Google has verified the address
        if (user.getProfileImage() == null) user.setProfileImage(g.picture());
        users.saveAndFlush(user);
        audit.record(user.getId(), AuditService.LOGIN_GOOGLE);
        return respond(user);
    }

    // ---------------------------------------------------------------- password reset

    /** Always succeeds from the caller's view so the endpoint can't be used to discover accounts. */
    @Transactional
    public void requestPasswordReset(String rawEmail) {
        limiter.consume("forgot:ip:" + RequestInfo.ip(), 10, Duration.ofHours(1));
        users.findByEmailIgnoreCase(normalizeEmail(rawEmail)).ifPresent(user -> {
            if (!limiter.tryConsume("mail:" + user.getEmail(), 5, Duration.ofHours(1))) return;
            String token = newToken();
            PasswordResetToken t = new PasswordResetToken();
            t.setUserId(user.getId());
            t.setTokenHash(sha256(token));
            t.setExpiresAt(Instant.now().plus(RESET_TOKEN_TTL));
            resetTokens.save(t);
            deliver(user.getEmail(), emails.passwordReset(user.getName(), token));
            audit.record(user.getId(), AuditService.PASSWORD_RESET_REQUESTED);
        });
    }

    @Transactional
    public void resetPassword(String token, String newPassword) {
        limiter.consume("reset:ip:" + RequestInfo.ip(), 20, Duration.ofHours(1));
        PasswordResetToken t = resetTokens.findByTokenHash(sha256(token))
            .filter(x -> x.getUsedAt() == null && x.getExpiresAt().isAfter(Instant.now()))
            .orElseThrow(() -> ApiException.badRequest("INVALID_RESET_TOKEN", "This reset link is invalid or has expired"));
        User user = users.findById(t.getUserId()).orElseThrow(() -> ApiException.notFound("User"));
        PasswordPolicy.validate(newPassword, user.getEmail(), user.getName());
        user.setPasswordHash(passwordEncoder.encode(newPassword));
        user.setEmailVerified(true); // the reset link went to this mailbox, which proves ownership
        user.setTokenVersion(user.getTokenVersion() + 1); // signs out every device
        resetTokens.invalidateAllForUser(user.getId());
        verifyTokens.invalidateAllForUser(user.getId());
        limiter.clear("login:email:" + user.getEmail());
        audit.record(user.getId(), AuditService.PASSWORD_RESET);
        deliver(user.getEmail(), emails.passwordChanged(user.getName()));
    }

    // ---------------------------------------------------------------- helpers

    public AuthResponse respond(User user) {
        TokenService.IssuedToken token = tokenService.issue(user);
        return new AuthResponse(token.value(), token.expiresAt(), UserDto.from(user));
    }

    /** A mail failure must never break (or, by erroring, reveal anything about) the request; users can resend. */
    void deliver(String to, AuthEmails.Message m) {
        try {
            mailer.send(to, m.subject(), m.body());
        } catch (RuntimeException e) {
            log.error("Could not send \"{}\" email: {}", m.subject(), e.toString());
        }
    }

    private static String newToken() {
        byte[] bytes = new byte[32];
        RANDOM.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    static String normalizeEmail(String email) {
        return email == null ? null : email.trim().toLowerCase(Locale.ROOT);
    }

    static String sha256(String value) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
