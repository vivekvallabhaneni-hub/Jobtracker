package com.jobtracker.enrichment;

import java.io.IOException;
import java.io.InputStream;
import java.net.InetAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Locale;

import org.jsoup.Jsoup;
import org.springframework.stereotype.Component;

/**
 * Fetches a job page on behalf of the user. The URL comes from the user's browser, so it is untrusted:
 * every hop (including redirects) must be http(s) on a standard port and resolve only to public IP addresses,
 * so the server can't be used to reach internal services or cloud metadata endpoints (SSRF).
 * Size and time are capped. Note: DNS is resolved once for the check and again by the HTTP client; for a hardened
 * deployment also run this behind an egress proxy that blocks private ranges.
 */
@Component
public class SafePageFetcher implements PageFetcher {

    private static final int MAX_REDIRECTS = 4;
    private static final int MAX_BYTES = 2 * 1024 * 1024;
    private static final Duration TIMEOUT = Duration.ofSeconds(8);

    private final HttpClient client = HttpClient.newBuilder()
        .followRedirects(HttpClient.Redirect.NEVER) // redirects are followed manually so each hop is validated
        .connectTimeout(Duration.ofSeconds(5))
        .build();

    @Override
    public FetchedPage fetch(String url) throws IOException, InterruptedException {
        URI uri = URI.create(url);
        for (int hop = 0; hop <= MAX_REDIRECTS; hop++) {
            assertSafe(uri);
            HttpRequest request = HttpRequest.newBuilder(uri)
                .timeout(TIMEOUT)
                .header("User-Agent", "Mozilla/5.0 (compatible; JobTrackerBot/1.0)")
                .header("Accept", "text/html,application/xhtml+xml")
                .header("Accept-Language", "en")
                .GET().build();
            HttpResponse<InputStream> response = client.send(request, HttpResponse.BodyHandlers.ofInputStream());
            int status = response.statusCode();

            if (status >= 300 && status < 400) {
                String location = response.headers().firstValue("Location").orElse(null);
                response.body().close();
                if (location == null) return new FetchedPage(uri.toString(), status, null);
                uri = uri.resolve(location);
                continue;
            }

            String contentType = response.headers().firstValue("Content-Type").orElse("").toLowerCase(Locale.ROOT);
            if (!contentType.contains("html")) {
                response.body().close();
                return new FetchedPage(uri.toString(), status, null);
            }
            try (InputStream in = response.body()) {
                byte[] bytes = in.readNBytes(MAX_BYTES);
                return new FetchedPage(uri.toString(), status,
                    Jsoup.parse(new java.io.ByteArrayInputStream(bytes), null, uri.toString()));
            }
        }
        throw new IOException("Too many redirects");
    }

    static void assertSafe(URI uri) throws IOException {
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
        if (!scheme.equals("http") && !scheme.equals("https")) throw new UnsafeUrlException("Only http(s) links are allowed");
        if (uri.getUserInfo() != null) throw new UnsafeUrlException("Credentials in links are not allowed");
        int port = uri.getPort();
        if (port != -1 && port != 80 && port != 443) throw new UnsafeUrlException("Unusual ports are not allowed");
        String host = uri.getHost();
        if (host == null || host.isBlank()) throw new UnsafeUrlException("Link has no host");
        for (InetAddress address : InetAddress.getAllByName(host)) {
            if (!isPublic(address)) throw new UnsafeUrlException("Link points to a non-public address");
        }
    }

    static boolean isPublic(InetAddress a) {
        if (a.isAnyLocalAddress() || a.isLoopbackAddress() || a.isLinkLocalAddress() || a.isSiteLocalAddress() || a.isMulticastAddress()) {
            return false;
        }
        byte[] b = a.getAddress();
        if (b.length == 4) {
            int first = b[0] & 0xFF;
            int second = b[1] & 0xFF;
            if (first == 0) return false;                                  // 0.0.0.0/8
            if (first == 100 && second >= 64 && second <= 127) return false; // 100.64.0.0/10 carrier-grade NAT
            if (first == 192 && second == 0 && (b[2] & 0xFF) == 0) return false; // 192.0.0.0/24
            if (first == 198 && (second == 18 || second == 19)) return false;    // 198.18.0.0/15 benchmarking
            if (first >= 240) return false;                                // reserved / broadcast
        } else if (b.length == 16) {
            if ((b[0] & 0xFE) == 0xFC) return false;                       // fc00::/7 unique local
        }
        return true;
    }
}
