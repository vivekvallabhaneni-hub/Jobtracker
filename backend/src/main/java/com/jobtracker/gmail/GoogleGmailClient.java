package com.jobtracker.gmail;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;

import org.jsoup.Jsoup;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;
import org.springframework.web.util.UriComponentsBuilder;

import com.jobtracker.config.AppProperties;

import tools.jackson.databind.JsonNode;

/** Talks to Google over HTTPS. Only the read-only Gmail scope is ever requested. */
@Component
public class GoogleGmailClient implements GmailClient {

    static final String SCOPE = "https://www.googleapis.com/auth/gmail.readonly";
    private static final int MAX_BODY = 20_000;

    private final AppProperties.Gmail cfg;
    private final RestClient http;

    public GoogleGmailClient(AppProperties props) {
        this.cfg = props.gmail();
        SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
        f.setConnectTimeout(Duration.ofSeconds(5));
        f.setReadTimeout(Duration.ofSeconds(20));
        this.http = RestClient.builder().requestFactory(f).build();
    }

    @Override
    public boolean configured() {
        return notBlank(cfg.clientId()) && notBlank(cfg.clientSecret());
    }

    @Override
    public String authorizationUrl(String state) {
        return UriComponentsBuilder.fromUriString("https://accounts.google.com/o/oauth2/v2/auth")
            .queryParam("client_id", cfg.clientId())
            .queryParam("redirect_uri", cfg.redirectUri())
            .queryParam("response_type", "code")
            .queryParam("scope", SCOPE)
            .queryParam("access_type", "offline")   // a refresh token is needed to sync in the background
            .queryParam("prompt", "consent")        // makes Google always return that refresh token
            .queryParam("include_granted_scopes", "false")
            .queryParam("state", state)
            .build().encode().toUriString();
    }

    @Override
    public TokenSet exchangeCode(String code) {
        MultiValueMap<String, String> form = new LinkedMultiValueMap<>();
        form.add("code", code);
        form.add("client_id", cfg.clientId());
        form.add("client_secret", cfg.clientSecret());
        form.add("redirect_uri", cfg.redirectUri());
        form.add("grant_type", "authorization_code");
        return tokens(form, null);
    }

    @Override
    public TokenSet refresh(String refreshToken) {
        MultiValueMap<String, String> form = new LinkedMultiValueMap<>();
        form.add("refresh_token", refreshToken);
        form.add("client_id", cfg.clientId());
        form.add("client_secret", cfg.clientSecret());
        form.add("grant_type", "refresh_token");
        return tokens(form, refreshToken);
    }

    private TokenSet tokens(MultiValueMap<String, String> form, String existingRefresh) {
        try {
            JsonNode n = http.post().uri("https://oauth2.googleapis.com/token")
                .contentType(MediaType.APPLICATION_FORM_URLENCODED).body(form).retrieve().body(JsonNode.class);
            String refresh = n.hasNonNull("refresh_token") ? n.get("refresh_token").asString() : existingRefresh;
            return new TokenSet(n.get("access_token").asString(), refresh,
                Instant.now().plusSeconds(n.path("expires_in").asLong(3600)), n.path("scope").asString(""));
        } catch (HttpClientErrorException e) {
            int code = e.getStatusCode().value();
            if (code == 400 || code == 401) throw new AuthException("Google rejected the token request");
            throw e;
        }
    }

    @Override
    public String profileEmail(String accessToken) {
        JsonNode n = get("https://gmail.googleapis.com/gmail/v1/users/me/profile", accessToken);
        return n.path("emailAddress").asString("");
    }

    @Override
    public List<String> search(String accessToken, String query, int max) {
        List<String> ids = new ArrayList<>();
        String page = null;
        do {
            UriComponentsBuilder u = UriComponentsBuilder.fromUriString("https://gmail.googleapis.com/gmail/v1/users/me/messages")
                .queryParam("q", query).queryParam("maxResults", Math.min(100, max - ids.size()));
            if (page != null) u.queryParam("pageToken", page);
            JsonNode n = get(u.build().encode().toUriString(), accessToken);
            for (JsonNode m : n.path("messages")) ids.add(m.get("id").asString());
            page = n.hasNonNull("nextPageToken") ? n.get("nextPageToken").asString() : null;
        } while (page != null && ids.size() < max);
        return ids;
    }

    @Override
    public GmailMessage fetch(String accessToken, String id) {
        JsonNode m = get("https://gmail.googleapis.com/gmail/v1/users/me/messages/" + id + "?format=full", accessToken);
        String from = "";
        String subject = "";
        for (JsonNode h : m.path("payload").path("headers")) {
            String name = h.path("name").asString("");
            if (name.equalsIgnoreCase("From")) from = h.path("value").asString("");
            else if (name.equalsIgnoreCase("Subject")) subject = h.path("value").asString("");
        }
        StringBuilder plain = new StringBuilder();
        StringBuilder html = new StringBuilder();
        collect(m.path("payload"), plain, html);
        String body = plain.length() > 0 ? plain.toString() : Jsoup.parse(html.toString()).text();
        if (body.length() > MAX_BODY) body = body.substring(0, MAX_BODY);
        Instant received = m.hasNonNull("internalDate") ? Instant.ofEpochMilli(Long.parseLong(m.get("internalDate").asString())) : Instant.now();
        return new GmailMessage(id, m.path("threadId").asString(""), from, subject, m.path("snippet").asString(""), received, body);
    }

    private void collect(JsonNode part, StringBuilder plain, StringBuilder html) {
        String mime = part.path("mimeType").asString("");
        String data = part.path("body").path("data").asString("");
        if (!data.isEmpty()) {
            String text = new String(Base64.getUrlDecoder().decode(data), StandardCharsets.UTF_8);
            if (mime.equals("text/plain")) plain.append(text).append('\n');
            else if (mime.equals("text/html")) html.append(text).append('\n');
        }
        for (JsonNode child : part.path("parts")) collect(child, plain, html);
    }

    @Override
    public void revoke(String token) {
        try {
            MultiValueMap<String, String> form = new LinkedMultiValueMap<>();
            form.add("token", token);
            http.post().uri("https://oauth2.googleapis.com/revoke").contentType(MediaType.APPLICATION_FORM_URLENCODED).body(form).retrieve().toBodilessEntity();
        } catch (RuntimeException ignored) {
            // best effort: the local copy is deleted regardless
        }
    }

    private JsonNode get(String url, String accessToken) {
        try {
            return http.get().uri(URI.create(url)).headers(h -> h.setBearerAuth(accessToken)).retrieve().body(JsonNode.class);
        } catch (HttpClientErrorException e) {
            if (e.getStatusCode().value() == 401) throw new AuthException("Gmail access was rejected");
            throw e;
        }
    }

    private static boolean notBlank(String s) {
        return s != null && !s.isBlank();
    }
}
