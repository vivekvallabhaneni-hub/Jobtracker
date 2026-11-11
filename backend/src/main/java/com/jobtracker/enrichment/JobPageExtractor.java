package com.jobtracker.enrichment;

import java.net.URI;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.springframework.stereotype.Component;

import com.jobtracker.application.Enums.JobType;
import com.jobtracker.company.CompanyService;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Reads role / company (and extras) from a job page, in order of trust:
 * schema.org JobPosting data, then explicit "Role at Company" / "Company hiring Role" page titles,
 * then (on a company's own site only) the main heading and site name.
 * It deliberately returns nothing rather than guessing, because a wrong role is worse than a flagged one.
 */
@Component
public class JobPageExtractor {

    public record Extracted(String title, String company, String location, JobType jobType, String description) {
        public boolean isEmpty() {
            return title == null && company == null && location == null && jobType == null && description == null;
        }
    }

    private static final JsonMapper JSON = JsonMapper.builder().build();
    private static final Pattern LINKEDIN_TITLE = Pattern.compile("^(.{2,80}?) hiring (.{2,120}?)(?: in (.{2,80}?))?(?: \\| .*)?$");
    private static final Pattern AT_TITLE = Pattern.compile("^(.{2,120}?) (?:at|@) (.{2,80}?)(?: [|–—-] .*)?$");
    private static final Set<String> GENERIC = Set.of("careers", "career", "jobs", "job", "home", "apply", "application", "login", "sign in");

    public Extracted extract(Document doc, String pageUrl) {
        String host = hostOf(pageUrl);
        boolean ownSite = host != null && CompanyService.guessFromHost(host) != null;

        String title = null, company = null, location = null, description = null;
        JobType jobType = null;

        // 1) schema.org JobPosting
        JsonNode job = findJobPosting(doc);
        if (job != null) {
            title = text(job.get("title"));
            JsonNode org = job.get("hiringOrganization");
            company = org == null ? null : (org.isString() ? text(org) : text(org.get("name")));
            location = locationOf(job.get("jobLocation"), job.get("jobLocationType"));
            jobType = jobTypeOf(job.get("employmentType"));
            description = plain(text(job.get("description")));
        }

        // 2) explicit page-title patterns
        String pageTitle = firstNonBlank(meta(doc, "og:title"), doc.title());
        if ((title == null || company == null) && pageTitle != null) {
            Matcher m = LINKEDIN_TITLE.matcher(pageTitle.trim());
            if (m.matches()) {
                if (company == null) company = clean(m.group(1));
                if (title == null) title = clean(m.group(2));
                if (location == null && m.group(3) != null) location = clean(m.group(3));
            } else if ((m = AT_TITLE.matcher(pageTitle.trim())).matches()) {
                if (title == null) title = clean(m.group(1));
                if (company == null) company = clean(m.group(2));
            }
        }

        // 3) company's own site: main heading + site name / hostname
        if (ownSite) {
            if (title == null) {
                Element h1 = doc.selectFirst("h1");
                String t = h1 == null ? null : clean(h1.text());
                if (t != null && t.length() <= 120) title = t;
            }
            if (company == null) {
                company = firstNonBlank(stripCareers(meta(doc, "og:site_name")), CompanyService.guessFromHost(host));
            }
        }

        if (description == null) {
            Element desc = doc.selectFirst("#job-details, #jobDescriptionText, [class*=job-desc], [class*=jobDescription], [itemprop=description]");
            description = desc == null ? null : plain(desc.wholeText());
        }
        return new Extracted(notGeneric(title), notGeneric(company), location, jobType, description);
    }

    // ------------------------------------------------------------------ helpers
    private static JsonNode findJobPosting(Document doc) {
        for (Element script : doc.select("script[type=application/ld+json]")) {
            try {
                JsonNode hit = scan(JSON.readTree(script.data()));
                if (hit != null) return hit;
            } catch (RuntimeException e) {
                // malformed JSON-LD is common; ignore it
            }
        }
        return null;
    }

    private static JsonNode scan(JsonNode node) {
        if (node == null) return null;
        if (node.isArray()) {
            for (JsonNode child : node) {
                JsonNode hit = scan(child);
                if (hit != null) return hit;
            }
            return null;
        }
        if (!node.isObject()) return null;
        JsonNode type = node.get("@type");
        boolean isJob = type != null && (type.isArray()
            ? java.util.stream.StreamSupport.stream(type.spliterator(), false).anyMatch(t -> "JobPosting".equals(text(t)))
            : "JobPosting".equals(text(type)));
        if (isJob) return node;
        return scan(node.get("@graph"));
    }

    private static String locationOf(JsonNode jobLocation, JsonNode locationType) {
        java.util.LinkedHashSet<String> places = new java.util.LinkedHashSet<>();
        if (jobLocation != null) {
            Iterable<JsonNode> items = jobLocation.isArray() ? jobLocation : java.util.List.of(jobLocation);
            for (JsonNode loc : items) {
                JsonNode addr = loc.get("address");
                if (addr == null) continue;
                String city = text(addr.get("addressLocality"));
                String region = text(addr.get("addressRegion"));
                String joined = java.util.stream.Stream.of(city, region).filter(s -> s != null && !s.isBlank())
                    .collect(java.util.stream.Collectors.joining(", "));
                if (!joined.isBlank()) places.add(joined);
            }
        }
        if (!places.isEmpty()) return String.join(" · ", places.stream().limit(3).toList());
        return locationType != null && text(locationType) != null && text(locationType).equalsIgnoreCase("TELECOMMUTE") ? "Remote" : null;
    }

    private static JobType jobTypeOf(JsonNode employmentType) {
        if (employmentType == null) return null;
        String s = (employmentType.isArray()
            ? java.util.stream.StreamSupport.stream(employmentType.spliterator(), false).map(JobPageExtractor::text).collect(java.util.stream.Collectors.joining(" "))
            : text(employmentType));
        if (s == null) return null;
        s = s.toLowerCase(Locale.ROOT);
        if (s.contains("intern")) return JobType.INTERNSHIP;
        if (s.contains("contract") || s.contains("temporary") || s.contains("freelance")) return JobType.CONTRACT;
        if (s.contains("part")) return JobType.PART_TIME;
        if (s.contains("full") || s.contains("permanent")) return JobType.FULL_TIME;
        return null;
    }

    private static String text(JsonNode n) {
        return n == null || n.isNull() || !n.isString() ? null : n.asString().trim();
    }

    private static String meta(Document doc, String property) {
        Element e = doc.selectFirst("meta[property=" + property + "], meta[name=" + property + "]");
        return e == null ? null : e.attr("content").trim();
    }

    private static String plain(String s) {
        if (s == null || s.isBlank()) return null;
        String t = org.jsoup.Jsoup.parse(s).text().trim();
        return t.isEmpty() ? null : t.substring(0, Math.min(t.length(), 20_000));
    }

    private static String clean(String s) {
        if (s == null) return null;
        String t = s.replaceAll("\\s+", " ").trim();
        return t.isEmpty() ? null : t.substring(0, Math.min(t.length(), 255));
    }

    private static String stripCareers(String s) {
        if (s == null) return null;
        return clean(s.replaceAll("(?i)\\b(careers?|jobs|hiring|recruitment)\\b", " ").replaceAll("[|–—:-]+", " "));
    }

    private static String notGeneric(String s) {
        return s == null || GENERIC.contains(s.toLowerCase(Locale.ROOT)) ? null : s;
    }

    private static String firstNonBlank(String... values) {
        for (String v : values) if (v != null && !v.isBlank()) return v;
        return null;
    }

    private static String hostOf(String url) {
        try {
            String h = URI.create(url).getHost();
            return h == null ? null : h.toLowerCase(Locale.ROOT).replaceFirst("^www\\.", "");
        } catch (IllegalArgumentException e) {
            return null;
        }
    }
}
