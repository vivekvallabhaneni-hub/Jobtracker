-- V7: applications can be created from a confirmation email in the user's Gmail (no extension needed).
ALTER TABLE applications DROP CONSTRAINT IF EXISTS applications_capture_source_check;
ALTER TABLE applications ADD CONSTRAINT applications_capture_source_check
    CHECK (capture_source IN ('EXTENSION_AUTO', 'EXTENSION_MANUAL', 'MANUAL', 'EMAIL'));
