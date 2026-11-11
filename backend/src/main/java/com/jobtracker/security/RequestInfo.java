package com.jobtracker.security;

import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;

import jakarta.servlet.http.HttpServletRequest;

/** Client address / browser of the current HTTP request (placeholders outside a request). */
public final class RequestInfo {

    private RequestInfo() {}

    private static HttpServletRequest request() {
        return RequestContextHolder.getRequestAttributes() instanceof ServletRequestAttributes a ? a.getRequest() : null;
    }

    /** Remote address as the servlet container sees it. Behind a proxy set server.forward-headers-strategy=framework. */
    public static String ip() {
        HttpServletRequest r = request();
        return r == null ? "unknown" : r.getRemoteAddr();
    }

    public static String userAgent() {
        HttpServletRequest r = request();
        String ua = r == null ? null : r.getHeader("User-Agent");
        return ua == null ? null : ua.substring(0, Math.min(ua.length(), 255));
    }
}
