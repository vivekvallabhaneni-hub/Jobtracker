package com.jobtracker.gmail;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Duration;
import java.util.Base64;

import org.junit.jupiter.api.Test;

import com.jobtracker.config.AppProperties;

class TokenCipherTest {

    private static TokenCipher cipher(String key, String jwtSecret) {
        return new TokenCipher(new AppProperties(new AppProperties.Jwt(jwtSecret, Duration.ofDays(7), "jobtracker"), new AppProperties.Google(""),
            "http://localhost:5173", new AppProperties.Cors("*"), new AppProperties.Mail(false, "x"),
            new AppProperties.Gmail("", "", "", key, false, Duration.ofMinutes(15))));
    }

    @Test
    void roundTripsAndNeverRepeats() {
        TokenCipher c = cipher("", "a-development-secret-that-is-long-enough-123");
        String a = c.encrypt("1//refresh-token");
        String b = c.encrypt("1//refresh-token");
        assertThat(a).isNotEqualTo(b).doesNotContain("refresh-token");
        assertThat(c.decrypt(a)).isEqualTo("1//refresh-token");
        assertThat(c.decrypt(b)).isEqualTo("1//refresh-token");
    }

    @Test
    void aDifferentKeyCannotReadIt() {
        String k1 = Base64.getEncoder().encodeToString(new byte[32]);
        byte[] other = new byte[32];
        other[0] = 1;
        String k2 = Base64.getEncoder().encodeToString(other);
        String stored = cipher(k1, "s").encrypt("secret");
        assertThatThrownBy(() -> cipher(k2, "s").decrypt(stored)).isInstanceOf(IllegalStateException.class);
    }

    @Test
    void tamperedDataIsRejected() {
        TokenCipher c = cipher("", "a-development-secret-that-is-long-enough-123");
        String stored = c.encrypt("secret");
        String tampered = stored.substring(0, stored.length() - 3) + (stored.endsWith("AAA") ? "BBB" : "AAA");
        assertThatThrownBy(() -> c.decrypt(tampered)).isInstanceOf(IllegalStateException.class);
    }

    @Test
    void signaturesDetectChanges() {
        TokenCipher c = cipher("", "a-development-secret-that-is-long-enough-123");
        String sig = c.sign("payload");
        assertThat(c.verifySignature("payload", sig)).isTrue();
        assertThat(c.verifySignature("payload2", sig)).isFalse();
    }

    @Test
    void aKeyOfTheWrongSizeIsRefused() {
        assertThatThrownBy(() -> cipher(Base64.getEncoder().encodeToString(new byte[16]), "s")).isInstanceOf(IllegalStateException.class);
    }
}
