package com.jobtracker.mail;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

/** app.mail.enabled=false: nothing is sent, the email is only logged. For tests/local experiments, never for production. */
@Component
@ConditionalOnProperty(name = "app.mail.enabled", havingValue = "false")
public class LoggingMailer implements Mailer {

    private static final Logger log = LoggerFactory.getLogger(LoggingMailer.class);

    @Override
    public void send(String to, String subject, String body) {
        log.info("[mail disabled] to={} subject={}\n{}", to, subject, body);
    }
}
