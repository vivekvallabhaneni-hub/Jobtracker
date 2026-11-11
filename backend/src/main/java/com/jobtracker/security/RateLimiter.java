package com.jobtracker.security;

import java.time.Duration;
import java.util.ArrayDeque;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import com.jobtracker.common.ApiException;

/**
 * Sliding-window limiter kept in memory (single instance). For several backend instances, back this with Redis
 * (it is already in docker-compose) so the limits are shared.
 */
@Component
public class RateLimiter {

    private final Map<String, ArrayDeque<Long>> hits = new ConcurrentHashMap<>();
    private volatile long lastSweep = System.currentTimeMillis();
    private final boolean enabled;

    /** app.security.rate-limits.enabled=false is for automated tests only. */
    public RateLimiter(@org.springframework.beans.factory.annotation.Value("${app.security.rate-limits.enabled:true}") boolean enabled) {
        this.enabled = enabled;
    }

    /** Counts one event for key; throws 429 when more than max events happened within window. */
    public void consume(String key, int max, Duration window) {
        if (!enabled) return;
        long now = System.currentTimeMillis();
        sweepOccasionally(now);
        ArrayDeque<Long> q = hits.computeIfAbsent(key, k -> new ArrayDeque<>());
        synchronized (q) {
            evict(q, now, window);
            if (q.size() >= max) throw tooMany(retryAfter(q, now, window));
            q.addLast(now);
        }
    }

    /** Like consume, but returns false instead of throwing (used where the caller must stay silent, e.g. email sending). */
    public boolean tryConsume(String key, int max, Duration window) {
        try {
            consume(key, max, window);
            return true;
        } catch (ApiException e) {
            return false;
        }
    }

    /** Throws 429 if key already has max or more recorded events in the window (does not record anything). */
    public void assertBelow(String key, int max, Duration window) {
        if (!enabled) return;
        long now = System.currentTimeMillis();
        ArrayDeque<Long> q = hits.get(key);
        if (q == null) return;
        synchronized (q) {
            evict(q, now, window);
            if (q.size() >= max) throw tooMany(retryAfter(q, now, window));
        }
    }

    public void record(String key, Duration window) {
        long now = System.currentTimeMillis();
        ArrayDeque<Long> q = hits.computeIfAbsent(key, k -> new ArrayDeque<>());
        synchronized (q) {
            evict(q, now, window);
            q.addLast(now);
        }
    }

    public void clear(String key) {
        hits.remove(key);
    }

    private static void evict(ArrayDeque<Long> q, long now, Duration window) {
        long cutoff = now - window.toMillis();
        while (!q.isEmpty() && q.peekFirst() <= cutoff) q.pollFirst();
    }

    private static long retryAfter(ArrayDeque<Long> q, long now, Duration window) {
        Long oldest = q.peekFirst();
        return oldest == null ? 1 : Math.max(1, (oldest + window.toMillis() - now + 999) / 1000);
    }

    private static ApiException tooMany(long retryAfterSeconds) {
        return new ApiException(HttpStatus.TOO_MANY_REQUESTS, "RATE_LIMITED",
            "Too many attempts. Please try again in " + humanize(retryAfterSeconds) + ".", Map.of("retryAfterSeconds", retryAfterSeconds));
    }

    private static String humanize(long seconds) {
        return seconds >= 120 ? (seconds + 59) / 60 + " minutes" : seconds + " seconds";
    }

    private void sweepOccasionally(long now) {
        if (now - lastSweep < 10 * 60_000L || hits.size() < 1000) return;
        lastSweep = now;
        hits.entrySet().removeIf(e -> {
            synchronized (e.getValue()) {
                Long newest = e.getValue().peekLast();
                return newest == null || now - newest > 2 * 3600_000L;
            }
        });
    }
}
