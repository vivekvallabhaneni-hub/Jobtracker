-- V4: an application can be saved with just its job link when the extension couldn't read the role/company.
-- The server then tries to read them from the link; these flags say what is still unknown.
ALTER TABLE applications
    ADD COLUMN needs_company          BOOLEAN     NOT NULL DEFAULT FALSE,
    ADD COLUMN needs_title            BOOLEAN     NOT NULL DEFAULT FALSE,
    ADD COLUMN enrichment_attempts    INT         NOT NULL DEFAULT 0,
    ADD COLUMN enrichment_attempted_at TIMESTAMPTZ;

CREATE INDEX ix_applications_needs_details ON applications (user_id)
    WHERE needs_company OR needs_title;
