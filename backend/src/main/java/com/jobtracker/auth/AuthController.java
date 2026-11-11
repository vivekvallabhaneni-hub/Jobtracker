package com.jobtracker.auth;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.jobtracker.auth.AuthDtos.AuthResponse;
import com.jobtracker.auth.AuthDtos.ForgotPasswordRequest;
import com.jobtracker.auth.AuthDtos.GoogleLoginRequest;
import com.jobtracker.auth.AuthDtos.LoginRequest;
import com.jobtracker.auth.AuthDtos.MessageResponse;
import com.jobtracker.auth.AuthDtos.ResendVerificationRequest;
import com.jobtracker.auth.AuthDtos.ResetPasswordRequest;
import com.jobtracker.auth.AuthDtos.SignupRequest;
import com.jobtracker.auth.AuthDtos.VerifyEmailRequest;

import jakarta.validation.Valid;

/** Public endpoints. Logout is client-side: the client discards its token (use /me/sessions/revoke to cancel all tokens). */
@RestController
@RequestMapping("/api/v1/auth")
public class AuthController {

    private final AuthService auth;

    public AuthController(AuthService auth) {
        this.auth = auth;
    }

    /** 202 whether or not the email already had an account; the user must confirm their email before signing in. */
    @PostMapping("/signup")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public MessageResponse signup(@Valid @RequestBody SignupRequest req) {
        auth.signup(req);
        return new MessageResponse("VERIFICATION_SENT");
    }

    @PostMapping("/verify-email")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void verifyEmail(@Valid @RequestBody VerifyEmailRequest req) {
        auth.verifyEmail(req.token());
    }

    @PostMapping("/resend-verification")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public MessageResponse resend(@Valid @RequestBody ResendVerificationRequest req) {
        auth.resendVerification(req.email());
        return new MessageResponse("VERIFICATION_SENT");
    }

    @PostMapping("/login")
    public AuthResponse login(@Valid @RequestBody LoginRequest req) {
        return auth.login(req.email(), req.password());
    }

    @PostMapping("/google")
    public AuthResponse google(@Valid @RequestBody GoogleLoginRequest req) {
        return auth.loginWithGoogle(req.idToken());
    }

    @PostMapping("/forgot-password")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public void forgotPassword(@Valid @RequestBody ForgotPasswordRequest req) {
        auth.requestPasswordReset(req.email());
    }

    @PostMapping("/reset-password")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void resetPassword(@Valid @RequestBody ResetPasswordRequest req) {
        auth.resetPassword(req.token(), req.password());
    }
}
