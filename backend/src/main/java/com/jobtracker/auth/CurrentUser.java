package com.jobtracker.auth;

import java.util.UUID;

import org.springframework.security.oauth2.jwt.Jwt;

/** Reads the signed-in user's ID from the bearer token (the JWT subject). */
public final class CurrentUser {

    private CurrentUser() {}

    public static UUID id(Jwt jwt) {
        return UUID.fromString(jwt.getSubject());
    }
}
