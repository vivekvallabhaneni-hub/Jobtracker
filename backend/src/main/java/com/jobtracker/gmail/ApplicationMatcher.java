package com.jobtracker.gmail;

import java.text.Normalizer;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;

import com.jobtracker.company.CompanyService;

/**
 * Works out which of the user's applications an email is about.
 *
 * The company is the anchor, and it is read mainly from the sender's own domain (careers@happiestminds.com ->
 * Happiest Minds), then from the display name, subject and text. The role then tells apart several applications at
 * the same company. A job ID in the email settles it outright.
 */
public final class ApplicationMatcher {

    private ApplicationMatcher() {}

    public record Candidate(UUID id, String companyName, String jobTitle, String externalJobId, Instant appliedAt,
                            boolean needsCompany, boolean needsTitle) {}

    public record Email(Senders.Sender sender, String subject, String body, Instant receivedAt) {}

    public record Scored(UUID applicationId, double total, double company, double role, boolean idHit, String why) {}

    public enum Outcome { AUTO, REVIEW, NONE }

    public record Decision(Outcome outcome, List<Scored> ranked) {
        public Scored best() {
            return ranked.isEmpty() ? null : ranked.get(0);
        }
    }

    private static final Set<String> STOP = Set.of("and", "the", "for", "of", "at", "in", "a", "an", "to", "with", "sr", "jr");
    private static final Pattern TITLE_SPLIT = Pattern.compile("\\s*[|–—]\\s*|\\s+-\\s+|\\(");

    /** Below this a company is not considered a possible match at all. */
    static final double COMPANY_GATE = 0.6;

    public static Decision decide(Email email, List<Candidate> candidates) {
        String subjectNorm = norm(email.subject());
        String bodyNorm = norm(email.body());
        String nameNorm = norm(email.sender().name());
        String rawText = (email.subject() + " " + email.body()).toLowerCase(Locale.ROOT);

        List<Scored> scored = new ArrayList<>();
        for (Candidate c : candidates) {
            boolean idHit = c.externalJobId() != null && c.externalJobId().length() >= 6 && rawText.contains(c.externalJobId().toLowerCase(Locale.ROOT));
            double company = c.needsCompany() ? 0 : companyScore(c.companyName(), email.sender(), nameNorm, subjectNorm, bodyNorm);
            if (company < COMPANY_GATE && !idHit) continue;
            double role = c.needsTitle() ? 0 : roleScore(c.jobTitle(), subjectNorm + " " + bodyNorm);
            double time = timeScore(c.appliedAt(), email.receivedAt());
            double total = 0.55 * company + 0.35 * role + 0.10 * time;
            if (time == 0) total *= 0.4; // an email that predates the application is probably about something else
            if (idHit) total = Math.max(total, 0.97);
            scored.add(new Scored(c.id(), round(total), round(company), round(role), idHit, explain(company, role, idHit, email)));
        }
        scored.sort(Comparator.comparingDouble(Scored::total).reversed());
        if (scored.isEmpty()) return new Decision(Outcome.NONE, List.of());

        Scored best = scored.get(0);
        double second = scored.size() > 1 ? scored.get(1).total() : 0;
        boolean clear = best.total() - second >= 0.15;
        boolean auto = best.idHit()
            || (best.total() >= 0.75 && clear)
            // one application at that company and the email comes from the company's own domain: the role is often not even mentioned
            || (scored.size() == 1 && best.company() >= 0.85 && best.total() >= 0.55);
        return new Decision(auto ? Outcome.AUTO : Outcome.REVIEW, scored.subList(0, Math.min(3, scored.size())));
    }

    // ------------------------------------------------------------------ company

    static double companyScore(String companyName, Senders.Sender sender, String nameNorm, String subjectNorm, String bodyNorm) {
        String norm = CompanyService.normalize(companyName == null ? "" : companyName);
        if (norm.isBlank()) return 0;
        String compact = norm.replace(" ", "");
        double best = 0;

        // 1) the sender's own domain (the main signal)
        if (!Senders.isThirdParty(sender.domain())) {
            String label = Senders.companyLabel(sender.domain());
            if (!label.isEmpty()) {
                String firstWord = norm.split(" ")[0];
                if (label.equals(compact)) best = 1.0;
                else if (label.length() >= 4 && compact.startsWith(label) && onlyGeneric(compact.substring(label.length()))) best = 0.9;
                else if (compact.length() >= 4 && label.startsWith(compact) && onlyGeneric(label.substring(compact.length()))) best = 0.9;
                else if (label.length() >= 3 && label.equals(initials(companyName))) best = 0.85;
                else if (firstWord.length() >= 5 && label.equals(firstWord)) best = 0.85;
            }
        }
        // 2) the company's name written out: sender's display name, then subject, then the text
        boolean shortName = !norm.contains(" ") && norm.length() <= 3;
        if (has(nameNorm, norm)) best = Math.max(best, shortName ? 0.7 : 0.9);
        if (has(subjectNorm, norm)) best = Math.max(best, shortName ? 0.6 : 0.85);
        if (has(bodyNorm, norm)) best = Math.max(best, shortName ? 0.5 : 0.7);
        return best;
    }

    /** Words that may follow or precede a company's name in its domain or legal name ("happiestminds" + "technologies"). */
    private static final Set<String> GENERIC = Set.of("technologies", "technology", "tech", "systems", "solutions", "services", "consulting",
        "consultancy", "software", "softwares", "labs", "global", "india", "limited", "ltd", "group", "corp", "corporation", "inc", "careers",
        "career", "jobs", "hr", "mail", "talent", "hiring", "recruitment", "recruit", "bpm", "digital", "infotech", "engineering", "networks",
        "international", "ventures", "holdings");

    /** True when rest is made only of generic words (or is empty); tries every split, so "technologies" is not eaten as "tech" + junk. */
    static boolean onlyGeneric(String rest) {
        if (rest.isEmpty()) return true;
        for (String g : GENERIC) {
            if (rest.startsWith(g) && onlyGeneric(rest.substring(g.length()))) return true;
        }
        return false;
    }

    /** "Tata Consultancy Services" -> "tcs" (legal suffixes such as Ltd are ignored). */
    static String initials(String companyName) {
        StringBuilder sb = new StringBuilder();
        for (String w : CompanyService.normalize(companyName).split(" ")) if (!w.isEmpty()) sb.append(w.charAt(0));
        return sb.toString();
    }

    // ------------------------------------------------------------------ role

    static double roleScore(String jobTitle, String textNorm) {
        if (jobTitle == null || jobTitle.isBlank()) return 0;
        String first = TITLE_SPLIT.split(jobTitle.trim())[0].trim();
        String phrase = norm(first);
        if (phrase.isEmpty()) return 0;
        if (has(textNorm, phrase)) return 1.0;
        List<String> tokens = new ArrayList<>();
        for (String t : phrase.split(" ")) if (t.length() >= 2 && !STOP.contains(t)) tokens.add(t);
        if (tokens.isEmpty()) return 0;
        long found = tokens.stream().filter(t -> has(textNorm, t)).count();
        double fraction = (double) found / tokens.size();
        return tokens.size() == 1 ? Math.min(0.6, fraction) : fraction;
    }

    // ------------------------------------------------------------------ time

    static double timeScore(Instant appliedAt, Instant receivedAt) {
        if (appliedAt == null || receivedAt == null) return 0.5;
        if (receivedAt.isBefore(appliedAt.minus(Duration.ofDays(1)))) return 0;
        long days = Duration.between(appliedAt, receivedAt).toDays();
        if (days <= 60) return 1.0;
        if (days <= 120) return 0.6;
        return 0.3;
    }

    // ------------------------------------------------------------------ helpers

    static String norm(String s) {
        if (s == null) return "";
        String ascii = Normalizer.normalize(s, Normalizer.Form.NFKD).replaceAll("\\p{M}", "");
        return ascii.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]+", " ").trim();
    }

    /** Whole-word phrase search in already normalised text. */
    static boolean has(String normText, String normPhrase) {
        if (normText.isEmpty() || normPhrase.isEmpty()) return false;
        return (" " + normText + " ").contains(" " + normPhrase + " ");
    }

    private static double round(double v) {
        return Math.round(v * 1000.0) / 1000.0;
    }

    private static String explain(double company, double role, boolean idHit, Email email) {
        List<String> parts = new ArrayList<>();
        if (idHit) parts.add("the job ID is in the email");
        if (company >= 0.85) parts.add(Senders.isThirdParty(email.sender().domain()) ? "company named in the email" : "sender domain " + email.sender().domain() + " matches the company");
        else if (company >= COMPANY_GATE) parts.add("company named in the email");
        if (role >= 0.99) parts.add("role mentioned");
        else if (role >= 0.5) parts.add("role partly mentioned");
        return String.join(", ", parts);
    }
}
