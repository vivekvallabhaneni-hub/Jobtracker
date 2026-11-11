package com.jobtracker.mail;

/** Sends a plain-text email. Implementations: SMTP (default) or a logging stub for tests. */
public interface Mailer {

    void send(String to, String subject, String body);
}
