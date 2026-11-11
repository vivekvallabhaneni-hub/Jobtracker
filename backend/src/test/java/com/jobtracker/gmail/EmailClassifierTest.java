package com.jobtracker.gmail;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.gmail.EmailClassifier.Kind;

class EmailClassifierTest {

    private static EmailClassifier.Result c(String subject, String body) {
        return EmailClassifier.classify(subject, body);
    }

    @Test
    void rejection() {
        var r = c("Update on your application", "Thank you for your interest in the Software Engineer role. After careful consideration, we regret to inform you "
            + "that we will not be moving forward with your application.");
        assertThat(r.kind()).isEqualTo(Kind.REJECTED);
        assertThat(r.status()).isEqualTo(ApplicationStatus.REJECTED);
        assertThat(r.confidence()).isGreaterThanOrEqualTo(EmailProcessor.AUTO_APPLY_REJECTION);
        assertThat(r.reason()).contains("regret to inform");
    }

    @Test
    void rejectionInOtherWords() {
        assertThat(c("Your application", "Unfortunately, we have decided to move forward with other candidates.").kind()).isEqualTo(Kind.REJECTED);
        assertThat(c("Application status", "You have not been selected for this position.").kind()).isEqualTo(Kind.REJECTED);
        assertThat(c("Re: Backend role", "We are unable to offer you the position at this time.").kind()).isEqualTo(Kind.REJECTED);
    }

    @Test
    void rejectionThatMentionsTheInterviewIsStillARejection() {
        assertThat(c("Thank you for interviewing", "Thank you for interviewing with us last week. We regret to inform you that we will not proceed.").kind())
            .isEqualTo(Kind.REJECTED);
    }

    @Test
    void offer() {
        var r = c("Offer letter - Backend Engineer", "We are pleased to offer you the position of Backend Engineer. Please find your offer letter attached.");
        assertThat(r.kind()).isEqualTo(Kind.OFFER);
        assertThat(r.status()).isEqualTo(ApplicationStatus.OFFER);
    }

    @Test
    void interview() {
        var r = c("Interview invitation", "We would like to invite you for a technical interview. Please share your availability.");
        assertThat(r.kind()).isEqualTo(Kind.INTERVIEW);
        assertThat(r.status()).isEqualTo(ApplicationStatus.INTERVIEW);
    }

    @Test
    void anUnfortunateRescheduleIsNotARejection() {
        assertThat(c("Interview rescheduled", "Unfortunately we need to reschedule your interview to Friday 3 PM.").kind()).isEqualTo(Kind.INTERVIEW);
    }

    @Test
    void assessment() {
        var r = c("Next step", "Please complete the online assessment on HackerRank within 3 days.");
        assertThat(r.kind()).isEqualTo(Kind.ASSESSMENT);
        assertThat(r.status()).isEqualTo(ApplicationStatus.ASSESSMENT);
    }

    @Test
    void shortlisted() {
        assertThat(c("Good news", "Your profile has been shortlisted for the next round.").kind()).isEqualTo(Kind.SHORTLISTED);
    }

    @Test
    void receipt() {
        var r = c("Thank you for applying", "We have received your application for the Data Analyst role.");
        assertThat(r.kind()).isEqualTo(Kind.CONFIRMATION);
        assertThat(r.status()).isEqualTo(ApplicationStatus.APPLIED);
    }

    @Test
    void jobAlertsAndPromotionsAreNotHiringEmails() {
        assertThat(c("Job alert: 10 new jobs matching your profile", "Apply now to similar jobs. Unsubscribe anytime.").kind()).isEqualTo(Kind.NONE);
        assertThat(c("Special offer: 50% off", "Limited time offer on courses.").kind()).isEqualTo(Kind.NONE);
        assertThat(c("Your electricity bill is ready", "Amount due: 1200").kind()).isEqualTo(Kind.NONE);
    }

    @Test
    void aBareUnfortunatelyIsNotEnough() {
        assertThat(c("Hello", "Unfortunately the cafeteria is closed today.").kind()).isEqualTo(Kind.NONE);
    }
}
