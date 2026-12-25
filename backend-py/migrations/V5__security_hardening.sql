-- V5: email verification, revocable sessions, and a per-user security activity log.

-- A JWT carries the user's token_version; bumping it (password change/reset, "log out everywhere") invalidates every
-- token issued before, on every device and in the extension.
ALTER TABLE users ADD COLUMN token_version INT NOT NULL DEFAULT 0;

CREATE TABLE email_verification_tokens (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    token_hash  VARCHAR(64) NOT NULL,          -- SHA-256 of the emailed token; the raw token is never stored
    expires_at  TIMESTAMPTZ NOT NULL,
    used_at     TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_email_verification_tokens_hash ON email_verification_tokens (token_hash);
CREATE INDEX ix_email_verification_tokens_user ON email_verification_tokens (user_id);

-- Security-relevant events for the account owner to review ("was that me?") and for incident investigation.
CREATE TABLE audit_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    event_type  VARCHAR(48) NOT NULL,
    ip_address  VARCHAR(64),
    user_agent  VARCHAR(255),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_events_user_time ON audit_events (user_id, created_at DESC);
