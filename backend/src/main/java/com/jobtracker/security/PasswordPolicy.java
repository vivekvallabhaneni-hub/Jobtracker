package com.jobtracker.security;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;

import org.springframework.http.HttpStatus;

import com.jobtracker.common.ApiException;

/**
 * Server-side password rules (the UI only mirrors them): at least 10 characters, at most 72 bytes (bcrypt's limit),
 * not a well-known password, and not built from the user's own name or email.
 */
public final class PasswordPolicy {

    public static final int MIN_LENGTH = 10;
    static final int MAX_BYTES = 72;

    private static final Set<String> COMMON = Set.of(
        "password", "passwrd", "passw", "passwort", "qwerty", "qwertyuiop", "qwertyui", "asdfghjkl", "zxcvbnm", "letmein", "welcome", "admin",
        "administrator", "iloveyou", "monkey", "dragon", "football", "baseball", "basketball", "abcdef", "abcdefgh", "abcdefghij",
        "trustno", "sunshine", "princess", "master", "shadow", "superman", "batman", "login", "whatever", "starwars", "hello",
        "helloworld", "freedom", "jobtracker", "changeme", "secret", "computer", "internet", "samsung", "google",
        "mustang", "michael", "jennifer", "charlie", "access", "flower", "loveme", "ninja", "cricket", "india",
        "iloveindia", "krishna", "ganesh", "sachin", "nxtwave", "naukri", "linkedin");

    private PasswordPolicy() {}

    /** @throws ApiException 400 WEAK_PASSWORD with a message the user can act on */
    public static void validate(String password, String email, String name) {
        if (password == null || password.length() < MIN_LENGTH) throw weak("Use at least " + MIN_LENGTH + " characters.");
        if (password.getBytes(StandardCharsets.UTF_8).length > MAX_BYTES) throw weak("Use at most 72 bytes (about 72 characters).");
        if (password.chars().distinct().count() < 4) throw weak("That password is too repetitive.");

        String lower = password.toLowerCase(Locale.ROOT);
        String letters = lower.replaceAll("[^a-z]", "");
        if (letters.isEmpty()) throw weak("Include some letters, not only numbers and symbols.");
        if (COMMON.contains(letters) || COMMON.stream().anyMatch(c -> c.length() >= 5 && letters.equals(c + c))) {
            throw weak("That password is too common. Try a longer phrase that is unique to you.");
        }
        for (String personal : personalParts(email, name)) {
            if (lower.contains(personal)) throw weak("Don't build your password from your name or email.");
        }
    }

    private static List<String> personalParts(String email, String name) {
        List<String> parts = new ArrayList<>();
        if (email != null) {
            String local = email.toLowerCase(Locale.ROOT).split("@")[0].replaceAll("[^a-z0-9]", "");
            if (local.length() >= 4) parts.add(local);
        }
        if (name != null) {
            for (String token : name.toLowerCase(Locale.ROOT).split("[^a-z0-9]+")) if (token.length() >= 4) parts.add(token);
        }
        return parts;
    }

    private static ApiException weak(String message) {
        return new ApiException(HttpStatus.BAD_REQUEST, "WEAK_PASSWORD", message);
    }
}
