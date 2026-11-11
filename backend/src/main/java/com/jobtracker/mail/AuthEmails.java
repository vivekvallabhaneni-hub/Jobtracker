package com.jobtracker.mail;

import org.springframework.stereotype.Component;

import com.jobtracker.config.AppProperties;

/** Wording of the account emails. Links always point at the dashboard (app.frontend-url). */
@Component
public class AuthEmails {

    private final String base;

    public AuthEmails(AppProperties props) {
        this.base = props.frontendUrl().replaceAll("/+$", "");
    }

    public record Message(String subject, String body) {}

    public Message verifyEmail(String name, String token) {
        return new Message("Confirm your email for Job Tracker",
            greeting(name) + "Confirm your email address to finish creating your Job Tracker account:\n\n"
                + base + "/verify-email?token=" + token + "\n\n"
                + "This link works once and expires in 24 hours. If you didn't create an account, you can ignore this email.\n");
    }

    public Message alreadyRegistered(String name) {
        return new Message("You already have a Job Tracker account",
            greeting(name) + "Someone (hopefully you) tried to sign up with this email address, but an account already exists.\n\n"
                + "Sign in: " + base + "/login\n"
                + "Forgot your password? " + base + "/forgot-password\n\n"
                + "If this wasn't you, nothing has changed and you can ignore this email.\n");
    }

    public Message passwordReset(String name, String token) {
        return new Message("Reset your Job Tracker password",
            greeting(name) + "Use this link to choose a new password:\n\n"
                + base + "/reset-password?token=" + token + "\n\n"
                + "It works once and expires in 30 minutes. If you didn't ask for this, ignore this email: your password is unchanged.\n");
    }

    public Message passwordChanged(String name) {
        return new Message("Your Job Tracker password was changed",
            greeting(name) + "The password for your Job Tracker account was just changed, and you were signed out of all other devices.\n\n"
                + "If this was you, no action is needed. If it wasn't, reset your password right away: " + base + "/forgot-password\n");
    }

    private static String greeting(String name) {
        return (name == null || name.isBlank() ? "Hi," : "Hi " + name.trim() + ",") + "\n\n";
    }
}
