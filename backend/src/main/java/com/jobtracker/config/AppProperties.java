package com.jobtracker.config;

import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** Typed view of the "app.*" settings in application.yml. */
@ConfigurationProperties(prefix = "app")
public record AppProperties(Jwt jwt, Google google, String frontendUrl, Cors cors, Mail mail, Gmail gmail) {

    /** enabled=false just logs emails (never use outside tests); from = sender address shown to users. */
    public record Mail(boolean enabled, String from) {}

    public record Jwt(String secret, Duration ttl, String issuer) {}

    public record Google(String clientId) {}

    public record Cors(String allowedOrigins) {}

    /**
     * Gmail inbox reading (read-only). clientId/clientSecret come from a Google Cloud "Web application" OAuth client;
     * redirectUri must be listed there exactly. encryptionKey (base64, 32 bytes) protects the stored Google tokens.
     */
    public record Gmail(String clientId, String clientSecret, String redirectUri, String encryptionKey,
                        boolean schedulerEnabled, Duration syncInterval) {}

}
