package com.jobtracker.auth;

import java.time.Instant;

import com.jobtracker.user.UserDto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** Request/response bodies for /api/v1/auth. Password strength itself is enforced by PasswordPolicy. */
public final class AuthDtos {

    private AuthDtos() {}

    public record SignupRequest(
        @NotBlank @Size(max = 255) String name,
        @NotBlank @Email @Size(max = 320) String email,
        @NotBlank @Size(max = 200) String password) {}

    public record LoginRequest(@NotBlank @Email String email, @NotBlank @Size(max = 200) String password) {}

    public record GoogleLoginRequest(@NotBlank String idToken) {}

    public record ForgotPasswordRequest(@NotBlank @Email String email) {}

    public record ResetPasswordRequest(@NotBlank String token, @NotBlank @Size(max = 200) String password) {}

    public record VerifyEmailRequest(@NotBlank String token) {}

    public record ResendVerificationRequest(@NotBlank @Email String email) {}

    /** Signup never says whether the email was new, so the response is always the same. */
    public record MessageResponse(String status) {}

    public record AuthResponse(String token, Instant expiresAt, UserDto user) {}
}
