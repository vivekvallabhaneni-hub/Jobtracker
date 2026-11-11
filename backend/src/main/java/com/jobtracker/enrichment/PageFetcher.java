package com.jobtracker.enrichment;

import org.jsoup.nodes.Document;

/** Downloads a public web page. Replaceable in tests. */
public interface PageFetcher {

    /**
     * @param finalUrl the URL after redirects
     * @param status   HTTP status of the last response
     * @param document parsed HTML, or null when the response wasn't HTML
     */
    record FetchedPage(String finalUrl, int status, Document document) {}

    /** Thrown when the URL points somewhere the server must never fetch (private networks, odd schemes/ports). */
    class UnsafeUrlException extends RuntimeException {
        public UnsafeUrlException(String message) {
            super(message);
        }
    }

    FetchedPage fetch(String url) throws Exception;
}
