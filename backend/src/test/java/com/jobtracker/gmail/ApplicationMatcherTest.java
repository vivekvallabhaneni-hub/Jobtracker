package com.jobtracker.gmail;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import org.junit.jupiter.api.Test;

import com.jobtracker.gmail.ApplicationMatcher.Candidate;
import com.jobtracker.gmail.ApplicationMatcher.Decision;
import com.jobtracker.gmail.ApplicationMatcher.Email;
import com.jobtracker.gmail.ApplicationMatcher.Outcome;

class ApplicationMatcherTest {

    private static final Instant APPLIED = Instant.parse("2026-05-01T10:00:00Z");
    private static final Instant GOT = Instant.parse("2026-05-10T10:00:00Z");

    private static Candidate app(String company, String title) {
        return new Candidate(UUID.randomUUID(), company, title, null, APPLIED, false, false);
    }

    private static Email mail(String from, String subject, String body) {
        return new Email(Senders.parse(from), subject, body, GOT);
    }

    @Test
    void companyIsReadFromTheSendersOwnDomain() {
        Candidate happiest = app("Happiest Minds Technologies", "Software Engineer");
        Decision d = ApplicationMatcher.decide(mail("Talent Team <careers@happiestminds.com>", "Update on your application", "We regret to inform you."), List.of(happiest));
        assertThat(d.outcome()).isEqualTo(Outcome.AUTO);
        assertThat(d.best().applicationId()).isEqualTo(happiest.id());
        assertThat(d.best().company()).isGreaterThanOrEqualTo(0.9);
    }

    @Test
    void subdomainsAndCountryDomainsStillIdentifyTheCompany() {
        Candidate c = app("Happiest Minds Technologies Pvt Ltd", "Software Engineer");
        assertThat(ApplicationMatcher.decide(mail("hr@mail.happiestminds.co.in", "Hello", "Update"), List.of(c)).outcome()).isEqualTo(Outcome.AUTO);
    }

    @Test
    void initialsOfTheCompanyMatchItsDomain() {
        Candidate tcs = app("Tata Consultancy Services", "Systems Engineer");
        Decision d = ApplicationMatcher.decide(mail("careers@tcs.com", "Application update", "We will not be moving forward."), List.of(tcs));
        assertThat(d.outcome()).isEqualTo(Outcome.AUTO);
    }

    @Test
    void anotherCompanysMailMatchesNothing() {
        Decision d = ApplicationMatcher.decide(mail("careers@infosys.com", "Update", "Thanks"), List.of(app("Happiest Minds Technologies", "Software Engineer")));
        assertThat(d.outcome()).isEqualTo(Outcome.NONE);
    }

    @Test
    void aLookAlikeDomainDoesNotCountAsTheCompany() {
        Decision d = ApplicationMatcher.decide(mail("careers@happiestminds.evil-site.com", "Update", "Thanks"), List.of(app("Happiest Minds Technologies", "Software Engineer")));
        assertThat(d.outcome()).isEqualTo(Outcome.NONE);
    }

    @Test
    void twoApplicationsAtOneCompanyAndNoRoleInTheEmailNeedsTheUsersHelp() {
        Candidate backend = app("Zoho Corporation", "Backend Engineer");
        Candidate qa = app("Zoho Corporation", "QA Analyst");
        Decision d = ApplicationMatcher.decide(mail("recruitment@zoho.com", "Your application", "We regret to inform you."), List.of(backend, qa));
        assertThat(d.outcome()).isEqualTo(Outcome.REVIEW);
        assertThat(d.ranked()).hasSize(2);
    }

    @Test
    void theRoleNamedInTheEmailPicksBetweenApplicationsAtOneCompany() {
        Candidate backend = app("Zoho Corporation", "Backend Engineer");
        Candidate qa = app("Zoho Corporation", "QA Analyst");
        Decision d = ApplicationMatcher.decide(mail("recruitment@zoho.com", "Your application for QA Analyst", "We would like to invite you for an interview."),
            List.of(backend, qa));
        assertThat(d.outcome()).isEqualTo(Outcome.AUTO);
        assertThat(d.best().applicationId()).isEqualTo(qa.id());
    }

    @Test
    void aHiringPlatformSenderTakesTheCompanyFromItsDisplayName() {
        Candidate stripe = app("Stripe", "Backend Engineer");
        Decision d = ApplicationMatcher.decide(mail("Stripe Recruiting <no-reply@greenhouse.io>", "Thanks for applying", "Your application to Stripe was received."),
            List.of(stripe));
        assertThat(d.outcome()).isEqualTo(Outcome.AUTO);
        assertThat(ApplicationMatcher.decide(mail("no-reply@greenhouse.io", "Hello", "Nothing here"), List.of(stripe)).outcome()).isEqualTo(Outcome.NONE);
    }

    @Test
    void aRecruitersPersonalMailboxOnlyGetsASuggestion() {
        Candidate zoho = app("Zoho Corporation", "Backend Engineer");
        Decision d = ApplicationMatcher.decide(mail("Priya <priya.recruits@gmail.com>", "Interview", "I am recruiting for Zoho Corporation and would like to schedule an interview."),
            List.of(zoho));
        assertThat(d.outcome()).isEqualTo(Outcome.REVIEW);
    }

    @Test
    void theJobIdInTheEmailSettlesIt() {
        Candidate c = new Candidate(UUID.randomUUID(), "Acme Robotics", "Role not detected", "R-2026-14432", APPLIED, false, true);
        Decision d = ApplicationMatcher.decide(mail("noreply@somevendor.io", "Application R-2026-14432", "Update on requisition R-2026-14432"), List.of(c));
        assertThat(d.outcome()).isEqualTo(Outcome.AUTO);
    }

    @Test
    void anEmailFromBeforeTheApplicationIsNotAutomaticallyLinked() {
        Candidate c = new Candidate(UUID.randomUUID(), "Happiest Minds Technologies", "Software Engineer", null, GOT.plusSeconds(86400 * 5), false, false);
        Decision d = ApplicationMatcher.decide(mail("careers@happiestminds.com", "Update", "We regret to inform you."), List.of(c));
        assertThat(d.outcome()).isNotEqualTo(Outcome.AUTO);
    }

    @Test
    void genericWordsMatchWhateverTheirOrder() {
        for (int i = 0; i < 50; i++) {
            assertThat(ApplicationMatcher.onlyGeneric("technologies")).isTrue();
            assertThat(ApplicationMatcher.onlyGeneric("technologiesindia")).isTrue();
            assertThat(ApplicationMatcher.onlyGeneric("techhr")).isTrue();
            assertThat(ApplicationMatcher.onlyGeneric("technologiesx")).isFalse();
            assertThat(ApplicationMatcher.onlyGeneric("evil")).isFalse();
        }
    }

    @Test
    void sendersAreParsed() {
        var s = Senders.parse("\"Careers, Acme\" <Jobs@Mail.Acme.co.in>");
        assertThat(s.name()).isEqualTo("Careers, Acme");
        assertThat(s.address()).isEqualTo("jobs@mail.acme.co.in");
        assertThat(Senders.companyLabel(s.domain())).isEqualTo("acme");
        assertThat(Senders.parse("plain@acme.com").domain()).isEqualTo("acme.com");
        assertThat(Senders.isJobBoard("jobalerts.linkedin.com")).isTrue();
        assertThat(Senders.isJobBoard("acme.com")).isFalse();
        assertThat(Senders.isThirdParty("boards.greenhouse.io")).isTrue();
        assertThat(Senders.isThirdParty("zoho.com")).isFalse();
    }
}
