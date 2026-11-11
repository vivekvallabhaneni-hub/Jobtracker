package com.jobtracker.security;

import java.util.UUID;

import org.springframework.security.oauth2.core.OAuth2Error;
import org.springframework.security.oauth2.core.OAuth2TokenValidator;
import org.springframework.security.oauth2.core.OAuth2TokenValidatorResult;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Component;

import com.jobtracker.user.UserRepository;

/**
 * A token is only valid while its "ver" claim equals the user's current token_version, and the account still exists.
 * Changing/resetting the password or "log out everywhere" bumps the version, which cancels every older token at once.
 */
@Component
public class SessionVersionValidator implements OAuth2TokenValidator<Jwt> {

    private static final OAuth2Error REVOKED = new OAuth2Error("invalid_token", "Session is no longer valid", null);

    private final UserRepository users;

    public SessionVersionValidator(UserRepository users) {
        this.users = users;
    }

    @Override
    public OAuth2TokenValidatorResult validate(Jwt jwt) {
        try {
            Long ver = jwt.getClaim("ver");
            Integer current = users.findTokenVersion(UUID.fromString(jwt.getSubject())).orElse(null);
            return ver != null && current != null && ver.intValue() == current
                ? OAuth2TokenValidatorResult.success() : OAuth2TokenValidatorResult.failure(REVOKED);
        } catch (RuntimeException e) {
            return OAuth2TokenValidatorResult.failure(REVOKED);
        }
    }
}
