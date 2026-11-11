package com.jobtracker.config;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

import jakarta.annotation.PostConstruct;

/**
 * With SPRING_PROFILES_ACTIVE=prod the application refuses to start while any development default is still in place
 * (known JWT secret, default database password, http:// dashboard, wildcard CORS, mail disabled). A misconfigured
 * production server fails loudly instead of running with guessable secrets.
 */
@Component
@Profile("prod")
public class ProductionSecurityGuard {

    private final AppProperties props;
    private final Environment env;

    public ProductionSecurityGuard(AppProperties props, Environment env) {
        this.props = props;
        this.env = env;
    }

    @PostConstruct
    void check() {
        List<String> problems = problems(props, env.getProperty("spring.datasource.password", ""));
        if (!problems.isEmpty()) {
            throw new IllegalStateException("Refusing to start in production with an insecure configuration:\n - " + String.join("\n - ", problems));
        }
    }

    static List<String> problems(AppProperties props, String dbPassword) {
        List<String> problems = new ArrayList<>();
        String secret = props.jwt().secret();
        if (secret == null || secret.startsWith("dev-only") || secret.getBytes(StandardCharsets.UTF_8).length < 32) {
            problems.add("JWT_SECRET must be set to a random value of at least 32 bytes (the built-in development default is public)");
        }
        if (dbPassword == null || dbPassword.isBlank() || dbPassword.equals("jobtracker")) {
            problems.add("DB_PASSWORD must be set to a strong password (not the development default)");
        }
        if (props.frontendUrl() == null || !props.frontendUrl().startsWith("https://")) {
            problems.add("FRONTEND_URL must be an https:// address (links in emails must not travel over plain HTTP)");
        }
        String origins = props.cors().allowedOrigins() == null ? "" : props.cors().allowedOrigins();
        if (origins.contains("*") || origins.contains("localhost")) {
            problems.add("CORS_ALLOWED_ORIGINS must list only your real dashboard origin and chrome-extension://<published-extension-id> (no wildcards, no localhost)");
        }
        if (!props.mail().enabled()) {
            problems.add("MAIL_ENABLED must be true (email verification and password reset need a real SMTP server)");
        }
        AppProperties.Gmail gmail = props.gmail();
        boolean gmailOn = gmail != null && gmail.clientId() != null && !gmail.clientId().isBlank();
        if (gmailOn) {
            if (gmail.encryptionKey() == null || gmail.encryptionKey().isBlank()) {
                problems.add("GMAIL_ENCRYPTION_KEY must be set (base64 of 32 random bytes) so Google tokens are encrypted with their own key");
            }
            if (gmail.redirectUri() == null || !gmail.redirectUri().startsWith("https://")) {
                problems.add("GMAIL_REDIRECT_URI must be an https:// address");
            }
        }
        return problems;
    }
}
