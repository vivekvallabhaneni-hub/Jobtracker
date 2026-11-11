package com.jobtracker.company;

import java.text.Normalizer;
import java.util.Arrays;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.jobtracker.common.ApiException;

@Service
public class CompanyService {

    /** Legal suffixes that don't distinguish companies ("Zoho Corporation Pvt. Ltd." == "Zoho"). */
    private static final Set<String> SUFFIXES = Set.of(
        "pvt", "private", "ltd", "limited", "llp", "llc", "inc", "incorporated", "corp", "corporation",
        "co", "company", "plc", "gmbh", "sa", "ag", "bv");
    private static final Pattern NON_ALNUM = Pattern.compile("[^a-z0-9]+");

    private final CompanyRepository companies;

    public CompanyService(CompanyRepository companies) {
        this.companies = companies;
    }

    @Transactional
    public Company findOrCreate(String rawName) {
        String name = rawName == null ? "" : rawName.trim().replaceAll("\\s+", " ");
        String normalized = normalize(name);
        if (normalized.isEmpty()) {
            throw ApiException.badRequest("INVALID_COMPANY", "Company name is required");
        }
        return companies.findByNormalizedName(normalized).orElseGet(() -> {
            companies.insertIfAbsent(name, normalized);
            return companies.findByNormalizedName(normalized).orElseThrow();
        });
    }

    /** Job boards and applicant-tracking systems host many companies, so their hostname says nothing about the employer. */
    private static final Pattern SHARED_HOSTS = Pattern.compile(
        "(^|\\.)(linkedin\\.com|naukri\\.com|indeed\\.[a-z.]+|wellfound\\.com|angel\\.co|instahyre\\.com|cutshort\\.io|glassdoor\\.[a-z.]+|"
            + "internshala\\.com|foundit\\.[a-z.]+|monsterindia\\.com|unstop\\.com|hirist\\.(tech|com)|iimjobs\\.com|apna\\.co|"
            + "greenhouse\\.io|lever\\.co|myworkdayjobs\\.com|workday\\.com|ashbyhq\\.com|smartrecruiters\\.com|icims\\.com|taleo\\.net|"
            + "successfactors\\.(com|eu)|jobvite\\.com|zohorecruit\\.(com|in)|keka\\.com|darwinbox\\.(in|com)|freshteam\\.com|"
            + "recruitee\\.com|breezy\\.hr|workable\\.com|teamtailor\\.com|personio\\.(de|com)|bamboohr\\.com|oraclecloud\\.com|"
            + "eightfold\\.ai|phenompeople\\.com|ripplehire\\.com|superset\\.com)$");
    private static final Set<String> GENERIC_LABELS = Set.of("careers", "career", "jobs", "job", "apply", "work", "hiring", "talent",
        "join", "recruit", "recruitment", "recruiting", "people", "en", "in", "global", "www");
    private static final Set<String> SECOND_LEVEL = Set.of("co", "com", "org", "net", "ac", "gov", "edu");

    /**
     * "careers.acme.co.in" -> "Acme". Only for a company's own website: returns null for job boards / ATS hosts
     * and when nothing sensible can be derived.
     */
    public static String guessFromHost(String host) {
        if (host == null || host.isBlank()) return null;
        String h = host.toLowerCase(Locale.ROOT).replaceFirst("^www\\.", "");
        if (SHARED_HOSTS.matcher(h).find()) return null;
        java.util.List<String> labels = new java.util.ArrayList<>(Arrays.asList(h.split("\\.")));
        if (labels.size() < 2) return null;
        labels.remove(labels.size() - 1); // TLD
        if (!labels.isEmpty() && SECOND_LEVEL.contains(labels.get(labels.size() - 1)) && labels.size() > 1) labels.remove(labels.size() - 1);
        String name = labels.stream().filter(l -> !GENERIC_LABELS.contains(l)).reduce((a, b) -> b).orElse(null);
        if (name == null || name.length() < 2) return null;
        return Character.toUpperCase(name.charAt(0)) + name.substring(1);
    }

    public static String normalize(String name) {
        String ascii = Normalizer.normalize(name, Normalizer.Form.NFKD).replaceAll("\\p{M}", "");
        String[] words = NON_ALNUM.matcher(ascii.toLowerCase(Locale.ROOT)).replaceAll(" ").trim().split(" ");
        int end = words.length;
        while (end > 1 && SUFFIXES.contains(words[end - 1])) end--; // keep at least one word
        return String.join(" ", java.util.Arrays.copyOf(words, end)).trim();
    }
}
