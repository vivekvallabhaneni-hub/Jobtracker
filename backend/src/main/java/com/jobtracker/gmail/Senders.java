package com.jobtracker.gmail;

import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Reads the "From" header and decides how much the sender's domain says about the employer.
 * Real replies normally come from the company's own domain (careers@happiestminds.com), so that domain is the
 * strongest sign of which company an email is about. Job boards (their alerts are noise) and hiring platforms
 * (Greenhouse, Lever, Workday, ...) or free mail (Gmail, Outlook, ...) say nothing about the employer, so for those the
 * company has to come from the sender's display name, the subject or the text.
 */
public final class Senders {

    private Senders() {}

    public record Sender(String name, String address, String domain) {}

    private static final Pattern NAMED = Pattern.compile("^\\s*\"?([^\"<]*?)\"?\\s*<([^>]+)>\\s*$");

    /** Job boards: what they send is job alerts and "someone viewed your profile". Not an answer from an employer. */
    private static final Pattern JOB_BOARDS = Pattern.compile(
        "(^|\\.)(linkedin\\.com|naukri\\.com|naukrigulf\\.com|indeed\\.[a-z.]+|wellfound\\.com|angel\\.co|instahyre\\.com|cutshort\\.io|"
            + "glassdoor\\.[a-z.]+|internshala\\.com|foundit\\.[a-z.]+|monsterindia\\.com|monster\\.com|unstop\\.com|hirist\\.(tech|com)|"
            + "iimjobs\\.com|apna\\.co|ziprecruiter\\.com|shine\\.com|timesjobs\\.com|jobsforher\\.com|dice\\.com|simplyhired\\.com|jooble\\.org)$");

    /** Hiring platforms, assessment vendors and free mail providers: they send for many employers. */
    private static final Pattern THIRD_PARTY = Pattern.compile(
        "(^|\\.)(greenhouse\\.io|greenhouse-mail\\.io|lever\\.co|hire\\.lever\\.co|myworkday\\.com|myworkdayjobs\\.com|workday\\.com|ashbyhq\\.com|"
            + "smartrecruiters\\.com|icims\\.com|taleo\\.net|successfactors\\.(com|eu)|jobvite\\.com|zohorecruit\\.(com|in)|keka\\.com|"
            + "darwinbox\\.(in|com)|freshteam\\.com|recruitee\\.com|breezy\\.hr|workable\\.com|teamtailor\\.com|personio\\.(de|com)|bamboohr\\.com|"
            + "oraclecloud\\.com|eightfold\\.ai|phenompeople\\.com|ripplehire\\.com|superset\\.com|hirevue\\.com|"
            + "hackerrank\\.com|hackerearth\\.com|codility\\.com|codesignal\\.com|mettl\\.com|cocubes\\.com|testgorilla\\.com|codingame\\.com|"
            + "devskiller\\.com|techgig\\.com|amcat\\.in|"
            + "gmail\\.com|googlemail\\.com|yahoo\\.[a-z.]+|outlook\\.com|hotmail\\.com|live\\.com|rediffmail\\.com|icloud\\.com|proton\\.me|protonmail\\.com)$");

    private static final Set<String> SECOND_LEVEL = Set.of("co", "com", "org", "net", "ac", "gov", "edu");

    public static Sender parse(String fromHeader) {
        if (fromHeader == null) return new Sender("", "", "");
        String name = "";
        String address = fromHeader.trim();
        Matcher m = NAMED.matcher(fromHeader);
        if (m.matches()) {
            name = m.group(1).trim();
            address = m.group(2).trim();
        } else if (address.contains("<") && address.contains(">")) {
            address = address.substring(address.indexOf('<') + 1, address.indexOf('>')).trim();
        }
        address = address.toLowerCase(Locale.ROOT);
        int at = address.lastIndexOf('@');
        String domain = at >= 0 ? address.substring(at + 1) : "";
        return new Sender(name, address, domain);
    }

    public static boolean isJobBoard(String domain) {
        return domain != null && JOB_BOARDS.matcher(domain).find();
    }

    /** True when the domain does not identify one employer (hiring platforms, assessment vendors, free mail). */
    public static boolean isThirdParty(String domain) {
        return domain == null || domain.isBlank() || THIRD_PARTY.matcher(domain).find();
    }

    /** "careers.happiestminds.co.in" -> "happiestminds" (letters and digits only), or "" when none can be derived. */
    public static String companyLabel(String domain) {
        if (domain == null || domain.isBlank()) return "";
        List<String> labels = new java.util.ArrayList<>(List.of(domain.toLowerCase(Locale.ROOT).split("\\.")));
        if (labels.size() < 2) return "";
        labels.remove(labels.size() - 1); // top-level domain
        if (labels.size() > 1 && SECOND_LEVEL.contains(labels.get(labels.size() - 1))) labels.remove(labels.size() - 1);
        return labels.get(labels.size() - 1).replaceAll("[^a-z0-9]", "");
    }
}
