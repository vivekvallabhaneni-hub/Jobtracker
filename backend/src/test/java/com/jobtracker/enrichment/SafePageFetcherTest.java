package com.jobtracker.enrichment;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.net.InetAddress;
import java.net.URI;

import org.junit.jupiter.api.Test;

/** The fetcher must never be usable to reach internal services (SSRF). IP literals are used, so no DNS is needed. */
class SafePageFetcherTest {

    private static boolean pub(String ip) throws Exception {
        return SafePageFetcher.isPublic(InetAddress.getByName(ip));
    }

    @Test
    void blocksPrivateLoopbackAndMetadataAddresses() throws Exception {
        for (String ip : new String[] {"127.0.0.1", "10.0.0.5", "172.16.3.4", "192.168.1.1", "169.254.169.254", "0.0.0.0",
            "100.64.0.1", "::1", "fc00::1", "fe80::1", "224.0.0.1", "255.255.255.255", "::ffff:10.0.0.1"}) {
            assertThat(pub(ip)).as(ip).isFalse();
        }
    }

    @Test
    void allowsPublicAddresses() throws Exception {
        assertThat(pub("8.8.8.8")).isTrue();
        assertThat(pub("1.1.1.1")).isTrue();
        assertThat(pub("2606:4700:4700::1111")).isTrue();
    }

    @Test
    void rejectsUnsafeUrlShapes() {
        for (String url : new String[] {"file:///etc/passwd", "ftp://example.com/a", "http://127.0.0.1/admin",
            "http://169.254.169.254/latest/meta-data", "http://[::1]/", "https://user:pw@8.8.8.8/", "http://8.8.8.8:6379/"}) {
            assertThatThrownBy(() -> SafePageFetcher.assertSafe(URI.create(url))).as(url)
                .isInstanceOf(PageFetcher.UnsafeUrlException.class);
        }
        // a public literal on a standard port passes
        org.junit.jupiter.api.Assertions.assertDoesNotThrow(() -> SafePageFetcher.assertSafe(URI.create("https://8.8.8.8/jobs/1")));
    }
}
