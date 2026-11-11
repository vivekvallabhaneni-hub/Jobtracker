package com.jobtracker.config;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;

import org.junit.jupiter.api.Test;

class ProductionSecurityGuardTest {

    private static AppProperties props(String secret, String frontend, String origins, boolean mail) {
        return new AppProperties(new AppProperties.Jwt(secret, Duration.ofDays(7), "jobtracker"), new AppProperties.Google(""),
            frontend, new AppProperties.Cors(origins), new AppProperties.Mail(mail, "Job Tracker <no-reply@example.com>"),
            new AppProperties.Gmail("", "", "", "", false, Duration.ofMinutes(15)));
    }

    @Test
    void developmentDefaultsAreRefused() {
        var problems = ProductionSecurityGuard.problems(
            props("dev-only-secret-change-me-0123456789abcdefghijklmnop", "http://localhost:5173",
                "http://localhost:5173,chrome-extension://*", false), "jobtracker");
        assertThat(problems).hasSize(5);
    }

    @Test
    void aProperConfigurationPasses() {
        var problems = ProductionSecurityGuard.problems(
            props("kz8Vq2mT9xWc4RbN7yLd0HsAe5UfJp3GtXo1CiMa6Zr", "https://app.example.com",
                "https://app.example.com,chrome-extension://abcdefghijklmnopabcdefghijklmnop", true), "S0me-Long-Random-Db-Password");
        assertThat(problems).isEmpty();
    }

    @Test
    void shortSecretsAreRefusedEvenIfNotTheDefault() {
        var problems = ProductionSecurityGuard.problems(
            props("too-short", "https://app.example.com", "https://app.example.com", true), "S0me-Long-Random-Db-Password");
        assertThat(problems).hasSize(1).first().asString().contains("JWT_SECRET");
    }
}
