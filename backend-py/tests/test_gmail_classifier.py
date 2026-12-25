"""Port of EmailClassifierTest.java."""
from app.enums import ApplicationStatus
from app.gmail.classifier import Kind, classify
from app.gmail.processor import AUTO_APPLY_REJECTION


def c(subject, body):
    return classify(subject, body)


def test_rejection():
    r = c("Update on your application", "Thank you for your interest in the Software Engineer role. After careful consideration, we regret to inform you "
          "that we will not be moving forward with your application.")
    assert r.kind == Kind.REJECTED
    assert r.status == ApplicationStatus.REJECTED
    assert r.confidence >= AUTO_APPLY_REJECTION
    assert "regret to inform" in r.reason


def test_rejection_in_other_words():
    assert c("Your application", "Unfortunately, we have decided to move forward with other candidates.").kind == Kind.REJECTED
    assert c("Application status", "You have not been selected for this position.").kind == Kind.REJECTED
    assert c("Re: Backend role", "We are unable to offer you the position at this time.").kind == Kind.REJECTED


def test_rejection_that_mentions_the_interview_is_still_a_rejection():
    assert c("Thank you for interviewing", "Thank you for interviewing with us last week. We regret to inform you that we will not proceed.").kind == Kind.REJECTED


def test_offer():
    r = c("Offer letter - Backend Engineer", "We are pleased to offer you the position of Backend Engineer. Please find your offer letter attached.")
    assert r.kind == Kind.OFFER
    assert r.status == ApplicationStatus.OFFER


def test_interview():
    r = c("Interview invitation", "We would like to invite you for a technical interview. Please share your availability.")
    assert r.kind == Kind.INTERVIEW
    assert r.status == ApplicationStatus.INTERVIEW


def test_an_unfortunate_reschedule_is_not_a_rejection():
    assert c("Interview rescheduled", "Unfortunately we need to reschedule your interview to Friday 3 PM.").kind == Kind.INTERVIEW


def test_assessment():
    r = c("Next step", "Please complete the online assessment on HackerRank within 3 days.")
    assert r.kind == Kind.ASSESSMENT
    assert r.status == ApplicationStatus.ASSESSMENT


def test_shortlisted():
    assert c("Good news", "Your profile has been shortlisted for the next round.").kind == Kind.SHORTLISTED


def test_receipt():
    r = c("Thank you for applying", "We have received your application for the Data Analyst role.")
    assert r.kind == Kind.CONFIRMATION
    assert r.status == ApplicationStatus.APPLIED


PHONEPE = ("Hi Alex,\n\nThank you for submitting your application for the position of Product Manager. We appreciate your interest "
           "in joining the team at PHONEPE LIMITED.\n\nOur hiring team is currently reviewing all applications. If your profile is shortlisted for this role, "
           "our team will contact you shortly to discuss the next steps in the interview process.\n\nIn the meantime, please feel free to refer to our company "
           "website at  https://www.phonepe.com/  to learn more about our culture, our values, and the work we do.\n\nThank you again for your time and interest.\n\n"
           "Best regards,\nPhonePe Recruitment Team")


def test_an_acknowledgement_that_merely_mentions_possible_next_steps_is_not_an_interview():
    r = c("Application received - Product Manager", PHONEPE)
    assert r.kind == Kind.CONFIRMATION
    assert r.status == ApplicationStatus.APPLIED
    # same text with a different subject must not change the answer
    assert c("Thank you for applying to PhonePe", PHONEPE).status == ApplicationStatus.APPLIED


def test_conditional_wording_is_never_news():
    assert c("Application update", "We are reviewing your application. Only shortlisted candidates will be contacted for the interview.").status == ApplicationStatus.APPLIED
    assert c("Thanks for applying", "Thank you for applying. Should you be selected, we will invite you to an interview.").status == ApplicationStatus.APPLIED
    assert c("Your application", "Our team is currently reviewing all applications and will be in touch.").status == ApplicationStatus.APPLIED


def test_real_interview_invites_are_still_recognised():
    assert c("Interview invitation", "Please let us know if you are available for an interview on Friday at 3 PM.").kind == Kind.INTERVIEW
    assert c("Next steps", "We would like to invite you to an interview. Please pick a slot using the calendar link below.").kind == Kind.INTERVIEW
    assert c("Good news", "Your profile has been shortlisted. We would like to schedule a technical interview.").kind == Kind.INTERVIEW


def test_a_rejection_inside_conditional_looking_text_is_still_a_rejection():
    assert c("Update", "If you have questions, reply here. We regret to inform you that we will not be moving forward.").kind == Kind.REJECTED


def test_job_alerts_and_promotions_are_not_hiring_emails():
    assert c("Job alert: 10 new jobs matching your profile", "Apply now to similar jobs. Unsubscribe anytime.").kind == Kind.NONE
    assert c("Special offer: 50% off", "Limited time offer on courses.").kind == Kind.NONE
    assert c("Your electricity bill is ready", "Amount due: 1200").kind == Kind.NONE


def test_a_bare_unfortunately_is_not_enough():
    assert c("Hello", "Unfortunately the cafeteria is closed today.").kind == Kind.NONE
