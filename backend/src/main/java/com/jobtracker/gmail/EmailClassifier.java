package com.jobtracker.gmail;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import com.jobtracker.application.Enums.ApplicationStatus;

/**
 * Decides what a hiring email says, from its wording. Rules rather than a model: they are predictable, free and
 * can be explained to the user ("matched: regret to inform"). Anything unclear gets a low score and is shown to the
 * user to confirm instead of changing a status on a guess.
 */
public final class EmailClassifier {

    private EmailClassifier() {}

    public enum Kind { REJECTED, OFFER, INTERVIEW, ASSESSMENT, SHORTLISTED, CONFIRMATION, NONE }

    /** status is what the email implies for the application (null when the email is not about a hiring decision). */
    public record Result(Kind kind, ApplicationStatus status, double confidence, String reason) {
        public static final Result NONE = new Result(Kind.NONE, null, 0, "Not a hiring email");
    }

    private record Rule(Kind kind, Pattern pattern, double weight) {}

    private static Rule r(Kind kind, double weight, String regex) {
        return new Rule(kind, Pattern.compile(regex, Pattern.CASE_INSENSITIVE | Pattern.DOTALL), weight);
    }

    /** Strongest first inside each kind does not matter: the best-scoring matching rule counts. */
    private static final List<Rule> RULES = List.of(
        // ---- rejected
        r(Kind.REJECTED, 0.93, "regret to (inform|tell|let you know|advise|share)"),
        r(Kind.REJECTED, 0.92, "not (been )?(selected|shortlisted|successful|chosen|considered)"),
        r(Kind.REJECTED, 0.92, "(will|would|are|is|can|could|am|do|does) not (be )?(moving|move|proceed|proceeding|progress|progressing|taking|pursue|pursuing|continue|continuing|going)"),
        r(Kind.REJECTED, 0.92, "not (be )?(moving|proceeding|going) forward"),
        r(Kind.REJECTED, 0.92, "(move|moving|proceed|proceeding|go|going|pursue|pursuing|continue|continuing)( forward| ahead)? with (other|another|different|a different)"),
        r(Kind.REJECTED, 0.9, "(decided|chosen|selected|opted).{0,60}other candidates"),
        r(Kind.REJECTED, 0.9, "no longer (under consideration|being considered|in consideration)"),
        r(Kind.REJECTED, 0.88, "unable to (offer|move|proceed|take|extend|invite|progress|continue)"),
        r(Kind.REJECTED, 0.85, "(position|role|vacancy) (has been|was|is now) (filled|closed|cancelled|canceled)"),
        r(Kind.REJECTED, 0.85, "application (was|has been|is) (unsuccessful|declined|rejected|not successful)"),
        r(Kind.REJECTED, 0.8, "\\bunsuccessful\\b"),
        r(Kind.REJECTED, 0.55, "\\bunfortunately\\b"),
        // ---- offer
        r(Kind.OFFER, 0.93, "(pleased|happy|delighted|excited|thrilled|glad) to (extend|offer|make you|welcome you)"),
        r(Kind.OFFER, 0.88, "offer letter|letter of (offer|intent)|offer of employment|employment offer|job offer"),
        r(Kind.OFFER, 0.85, "extend (you )?(an|the|our) (formal )?offer"),
        r(Kind.OFFER, 0.8, "congratulations.{0,200}(offer|selected|welcome|join)"),
        r(Kind.OFFER, 0.8, "(your|the) offer (is|has been|of|for)"),
        // ---- interview
        r(Kind.INTERVIEW, 0.9, "invite you (to|for) (an? |the )?(interview|call|chat|discussion|conversation|round)"),
        r(Kind.INTERVIEW, 0.85, "interview.{0,80}(invit|schedul|slot|availab|confirm|link|panel|zoom|google meet|teams|calendar|time)"),
        r(Kind.INTERVIEW, 0.85, "(invit|schedul|slot|availab|confirm|zoom|google meet|teams|calendar).{0,80}interview"),
        r(Kind.INTERVIEW, 0.8, "(technical|hr|managerial|final|first|second|panel|face[- ]to[- ]face|video|telephonic|virtual|onsite|on-site) (round|interview|discussion)"),
        r(Kind.INTERVIEW, 0.65, "would like to (schedule|speak|talk|connect|discuss|have a (call|chat))"),
        r(Kind.INTERVIEW, 0.62, "\\binterview\\b"),
        // ---- assessment
        r(Kind.ASSESSMENT, 0.88, "(online|coding|technical|aptitude|skills?|written|take[- ]home|pre[- ]?employment|video|logical|programming) (assessment|test|challenge|exam|assignment|screening)"),
        r(Kind.ASSESSMENT, 0.85, "assessment link|complete (the|this|your) (test|assessment|challenge)|attempt (the|this|your) (test|assessment)"),
        r(Kind.ASSESSMENT, 0.8, "hackerrank|hackerearth|codility|codesignal|mettl|cocubes|testgorilla|hirevue|codingame|devskiller|techgig|amcat"),
        // ---- shortlisted
        r(Kind.SHORTLISTED, 0.88, "\\bshort-?listed\\b"),
        r(Kind.SHORTLISTED, 0.85, "(selected|moving|moved|progress\\w*|advanc\\w*|proceed\\w*) (you )?(to|for|into|on to) the next (round|stage|step|phase)"),
        r(Kind.SHORTLISTED, 0.8, "your (profile|application|resume|cv|candidature) (has been|is|was) (selected|forwarded|found suitable|considered|shortlisted)"),
        r(Kind.SHORTLISTED, 0.8, "would like to (move|proceed) (forward|ahead)(?! with (other|another|different))"),
        r(Kind.SHORTLISTED, 0.75, "profile (matches|is a (good )?match|found suitable)"),
        r(Kind.SHORTLISTED, 0.7, "next (round|stage)"),
        // ---- received / acknowledged
        r(Kind.CONFIRMATION, 0.82, "thank(s| you) for (applying|your application|submitting your application)"),
        r(Kind.CONFIRMATION, 0.82, "(application|candidature) (has been |was |is )?(successfully )?(received|submitted|registered)"),
        r(Kind.CONFIRMATION, 0.82, "(we have|we've|we) received your (application|resume|cv|profile)"),
        r(Kind.CONFIRMATION, 0.8, "successfully applied|application confirmation|you('ve| have) applied"),
        r(Kind.CONFIRMATION, 0.75, "thank(s| you) for your interest in"),
        r(Kind.CONFIRMATION, 0.7, "(under review|being reviewed|reviewing your (application|profile|resume|cv))"));

    /** Bulk mail that mentions jobs but is not an answer about the user's application. */
    private static final Pattern MARKETING = Pattern.compile(
        "job alert|jobs for you|recommended jobs|new jobs|jobs matching|similar jobs|jobs you may|top companies|webinar|newsletter|% off|discount|"
            + "special offer|limited[- ]time offer|free trial|sale ends", Pattern.CASE_INSENSITIVE);

    /** When several kinds match strongly, the more decisive one wins: a rejection mentions the interview that happened, not the reverse. */
    private static final List<Kind> PRIORITY = List.of(Kind.REJECTED, Kind.OFFER, Kind.INTERVIEW, Kind.ASSESSMENT, Kind.SHORTLISTED, Kind.CONFIRMATION);

    private static final double STRONG = 0.8;
    private static final double MIN = 0.6;

    public static Result classify(String subject, String body) {
        String subj = clean(subject);
        String text = clean(subj + " . " + (body == null ? "" : body));
        double[] best = new double[Kind.values().length];
        String[] why = new String[Kind.values().length];
        for (Rule rule : RULES) {
            Matcher inSubject = rule.pattern().matcher(subj);
            boolean fromSubject = inSubject.find();
            Matcher m = fromSubject ? inSubject : rule.pattern().matcher(text);
            if (!fromSubject && !m.find()) continue;
            double score = Math.min(0.97, rule.weight() + (fromSubject ? 0.04 : 0));
            int i = rule.kind().ordinal();
            if (score > best[i]) {
                best[i] = score;
                why[i] = "\"" + abbreviate(m.group().trim(), 60) + "\"";
            }
        }

        Kind chosen = Kind.NONE;
        for (Kind k : PRIORITY) {
            if (best[k.ordinal()] >= STRONG) {
                chosen = k;
                break;
            }
        }
        if (chosen == Kind.NONE) {
            double top = 0;
            for (Kind k : PRIORITY) {
                if (best[k.ordinal()] >= MIN && best[k.ordinal()] > top) {
                    top = best[k.ordinal()];
                    chosen = k;
                }
            }
        }
        if (chosen == Kind.NONE) return Result.NONE;
        double score = best[chosen.ordinal()];
        if (score < 0.9 && MARKETING.matcher(text).find()) return new Result(Kind.NONE, null, 0, "Looks like a job alert or promotion");
        return new Result(chosen, statusOf(chosen), score, "Email says " + why[chosen.ordinal()]);
    }

    public static ApplicationStatus statusOf(Kind kind) {
        return switch (kind) {
            case REJECTED -> ApplicationStatus.REJECTED;
            case OFFER -> ApplicationStatus.OFFER;
            case INTERVIEW -> ApplicationStatus.INTERVIEW;
            case ASSESSMENT -> ApplicationStatus.ASSESSMENT;
            case SHORTLISTED -> ApplicationStatus.SHORTLISTED;
            case CONFIRMATION -> ApplicationStatus.APPLIED;
            case NONE -> null;
        };
    }

    private static String clean(String s) {
        if (s == null) return "";
        return s.replace('’', '\'').replace('‘', '\'').replaceAll("\\s+", " ").trim().toLowerCase(Locale.ROOT);
    }

    private static String abbreviate(String s, int max) {
        return s.length() <= max ? s : s.substring(0, max - 1) + "…";
    }

    static List<Kind> kinds() {
        return new ArrayList<>(PRIORITY);
    }
}
