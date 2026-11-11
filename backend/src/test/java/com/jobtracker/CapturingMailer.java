package com.jobtracker;

import java.util.List;
import java.util.Locale;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import com.jobtracker.mail.Mailer;

/** Stand-in for SMTP: keeps every email so tests can "open" the verification / reset links. */
public class CapturingMailer implements Mailer {

    public record Sent(String to, String subject, String body) {}

    private static final List<Sent> SENT = new CopyOnWriteArrayList<>();
    private static final Pattern TOKEN = Pattern.compile("token=([A-Za-z0-9_-]+)");

    @Override
    public void send(String to, String subject, String body) {
        SENT.add(new Sent(to.toLowerCase(Locale.ROOT), subject, body));
    }

    public static List<Sent> to(String email) {
        return SENT.stream().filter(s -> s.to().equals(email.toLowerCase(Locale.ROOT))).toList();
    }

    public static Sent last(String email, String subjectContains) {
        List<Sent> matches = to(email).stream().filter(s -> s.subject().contains(subjectContains)).toList();
        if (matches.isEmpty()) throw new AssertionError("No \"" + subjectContains + "\" email was sent to " + email + "; got " + to(email));
        return matches.get(matches.size() - 1);
    }

    public static boolean sentTo(String email, String subjectContains) {
        return to(email).stream().anyMatch(s -> s.subject().contains(subjectContains));
    }

    /** The one-time token inside the link of the most recent matching email. */
    public static String tokenIn(String email, String subjectContains) {
        Matcher m = TOKEN.matcher(last(email, subjectContains).body());
        if (!m.find()) throw new AssertionError("No token link in the email");
        return m.group(1);
    }
}
