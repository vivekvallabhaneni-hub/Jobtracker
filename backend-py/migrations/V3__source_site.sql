-- V3: record the exact website an application came from (e.g. "careers.acme.com"), so every platform is tracked
-- even when it isn't one of the named job boards.
ALTER TABLE applications ADD COLUMN source_site VARCHAR(255);

UPDATE applications
SET source_site = lower(regexp_replace(substring(job_url from '^[a-zA-Z]+://([^/:?#]+)'), '^www\.', ''))
WHERE job_url IS NOT NULL;
