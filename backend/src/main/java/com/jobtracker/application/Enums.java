package com.jobtracker.application;

/** Value sets shared by applications, events, the dashboard and the extension. Stored as their names. */
public final class Enums {

    private Enums() {}

    public enum ApplicationStatus {
        SAVED, APPLIED, ASSESSMENT, SHORTLISTED, INTERVIEW, OFFER, REJECTED, WITHDRAWN, NO_RESPONSE
    }

    /** Named job boards; anything else is CAREER_PAGE (or OTHER) and identified by Application.sourceSite. */
    public enum Platform {
        LINKEDIN, NAUKRI, INDEED, WELLFOUND, INSTAHYRE, CUTSHORT,
        GLASSDOOR, INTERNSHALA, FOUNDIT, UNSTOP, HIRIST, IIMJOBS, APNA,
        CAREER_PAGE, OTHER
    }

    public enum JobType {
        FULL_TIME, PART_TIME, INTERNSHIP, CONTRACT
    }

    public enum CaptureSource {
        /** Extension detected a confirmed submission on the page. */
        EXTENSION_AUTO,
        /** User pressed Save in the extension popup. */
        EXTENSION_MANUAL,
        /** Added in the dashboard. */
        MANUAL
    }

    public enum EventSource {
        EXTENSION, EMAIL, USER, SYSTEM
    }

    public enum EventType {
        SAVED, APPLIED, STATUS_CHANGED, NOTE, ARCHIVED, UNARCHIVED, EMAIL_RECEIVED, DETAILS_UPDATED
    }

    /** Dashboard tabs (PRD Module 3). */
    public enum View {
        ALL, APPLIED, ASSESSMENT, INTERVIEW, OFFER, REJECTED, ARCHIVED
    }
}
