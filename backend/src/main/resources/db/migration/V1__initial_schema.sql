-- V1: Initial schema for the Unified Job Application Tracker (PRD section 10).
-- UUID primary keys (safe to expose to the dashboard and extension), timestamps in UTC.

-- ---------------------------------------------------------------------------
-- Users & connected accounts
-- ---------------------------------------------------------------------------
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(255),
    email           VARCHAR(320) NOT NULL,
    password_hash   VARCHAR(255),            -- NULL for Google-only accounts
    profile_image   TEXT,
    email_verified  BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_users_email ON users (lower(email));

CREATE TABLE connected_accounts (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                  UUID         NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    provider                 VARCHAR(32)  NOT NULL,           -- GOOGLE_LOGIN, GMAIL
    provider_account_id      VARCHAR(255) NOT NULL,
    provider_email           VARCHAR(320),
    access_token_encrypted   TEXT,
    refresh_token_encrypted  TEXT,
    token_expiry             TIMESTAMPTZ,
    scopes                   TEXT,
    connection_status        VARCHAR(32)  NOT NULL DEFAULT 'ACTIVE'
                             CHECK (connection_status IN ('ACTIVE', 'EXPIRED', 'REVOKED', 'ERROR')),
    last_synced_at           TIMESTAMPTZ,
    sync_cursor              VARCHAR(255),                    -- e.g. Gmail historyId for incremental sync
    created_at               TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at               TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ux_connected_accounts_provider UNIQUE (user_id, provider, provider_account_id)
);

-- ---------------------------------------------------------------------------
-- Companies (shared across users)
-- ---------------------------------------------------------------------------
CREATE TABLE companies (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name             VARCHAR(255) NOT NULL,
    normalized_name  VARCHAR(255) NOT NULL,
    website          TEXT,
    domain           VARCHAR(255),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_companies_normalized_name ON companies (normalized_name);
CREATE INDEX ix_companies_domain ON companies (domain);

-- ---------------------------------------------------------------------------
-- Applications
-- ---------------------------------------------------------------------------
CREATE TABLE applications (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID         NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    company_id        UUID         NOT NULL REFERENCES companies (id),
    job_title         VARCHAR(255) NOT NULL,
    job_url           TEXT,
    platform          VARCHAR(32)  NOT NULL,   -- LINKEDIN, NAUKRI, INDEED, WELLFOUND, INSTAHYRE, CUTSHORT, CAREER_PAGE, OTHER
    location          VARCHAR(255),
    job_type          VARCHAR(32),             -- FULL_TIME, INTERNSHIP, CONTRACT, PART_TIME
    job_description   TEXT,
    external_job_id   VARCHAR(255),            -- requisition / job ID from the platform
    application_date  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    current_status    VARCHAR(32)  NOT NULL DEFAULT 'APPLIED'
                      CHECK (current_status IN ('SAVED', 'APPLIED', 'ASSESSMENT', 'SHORTLISTED', 'INTERVIEW',
                                                'OFFER', 'REJECTED', 'WITHDRAWN', 'NO_RESPONSE')),
    capture_source    VARCHAR(32)  NOT NULL DEFAULT 'MANUAL'
                      CHECK (capture_source IN ('EXTENSION_AUTO', 'EXTENSION_MANUAL', 'MANUAL')),
    notes             TEXT,
    archived_at       TIMESTAMPTZ,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ix_applications_user_date ON applications (user_id, application_date DESC);
CREATE INDEX ix_applications_user_status ON applications (user_id, current_status);
CREATE INDEX ix_applications_company ON applications (company_id);
-- Duplicate prevention: one application per user per platform job ID.
CREATE UNIQUE INDEX ux_applications_external_job
    ON applications (user_id, platform, external_job_id)
    WHERE external_job_id IS NOT NULL;

CREATE TABLE application_events (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id     UUID         NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    event_type         VARCHAR(48)  NOT NULL,  -- APPLIED, STATUS_CHANGED, EMAIL_RECEIVED, NOTE_ADDED, ...
    event_source       VARCHAR(32)  NOT NULL
                       CHECK (event_source IN ('EXTENSION', 'EMAIL', 'USER', 'SYSTEM')),
    event_description  TEXT,
    from_status        VARCHAR(32),
    to_status          VARCHAR(32),
    event_date         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    confidence_score   NUMERIC(4, 3) CHECK (confidence_score BETWEEN 0 AND 1),
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ix_application_events_app_date ON application_events (application_id, event_date);

-- ---------------------------------------------------------------------------
-- Email intelligence (metadata only — no full bodies stored)
-- ---------------------------------------------------------------------------
CREATE TABLE email_messages (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id              UUID         NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    connected_account_id UUID         REFERENCES connected_accounts (id) ON DELETE CASCADE,
    provider_message_id  VARCHAR(255) NOT NULL,
    provider_thread_id   VARCHAR(255),
    sender               VARCHAR(320),
    sender_domain        VARCHAR(255),
    subject              TEXT,
    snippet              TEXT,
    received_at          TIMESTAMPTZ,
    classification       VARCHAR(48),           -- CONFIRMATION, ASSESSMENT, SHORTLISTED, INTERVIEW_INVITE, ...
    classification_confidence NUMERIC(4, 3),
    processing_status    VARCHAR(32)  NOT NULL DEFAULT 'PENDING'
                         CHECK (processing_status IN ('PENDING', 'CLASSIFIED', 'MATCHED', 'NEEDS_REVIEW',
                                                      'IGNORED', 'FAILED')),
    created_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ux_email_messages_provider UNIQUE (user_id, provider_message_id)
);
CREATE INDEX ix_email_messages_thread ON email_messages (user_id, provider_thread_id);
CREATE INDEX ix_email_messages_status ON email_messages (processing_status);

CREATE TABLE application_email_mappings (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id       UUID         NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    email_message_id     UUID         NOT NULL REFERENCES email_messages (id) ON DELETE CASCADE,
    matching_confidence  NUMERIC(4, 3) CHECK (matching_confidence BETWEEN 0 AND 1),
    confirmation_status  VARCHAR(32)  NOT NULL DEFAULT 'AUTO'
                         CHECK (confirmation_status IN ('AUTO', 'PENDING_USER', 'CONFIRMED', 'REJECTED')),
    created_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ux_application_email UNIQUE (application_id, email_message_id)
);

-- ---------------------------------------------------------------------------
-- Reminders
-- ---------------------------------------------------------------------------
CREATE TABLE reminders (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID         NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    application_id  UUID         REFERENCES applications (id) ON DELETE CASCADE,
    reminder_type   VARCHAR(32)  NOT NULL,  -- FOLLOW_UP, ASSESSMENT_DEADLINE, INTERVIEW
    title           VARCHAR(255),
    scheduled_at    TIMESTAMPTZ  NOT NULL,
    completed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ix_reminders_due ON reminders (scheduled_at) WHERE completed_at IS NULL;
