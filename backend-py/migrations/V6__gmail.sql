-- V6: Gmail integration. Tokens live in connected_accounts (encrypted by the application, never plain text).
-- email_messages keeps metadata only (sender, subject, a short snippet): full bodies are read in memory and discarded.
ALTER TABLE email_messages
    ADD COLUMN sender_name      VARCHAR(255),
    ADD COLUMN suggested_status VARCHAR(32),   -- the status the email implies (APPLIED, SHORTLISTED, INTERVIEW, OFFER, REJECTED, ...)
    ADD COLUMN reason           TEXT,          -- why it was classified / matched this way (shown to the user)
    ADD COLUMN reviewed_at      TIMESTAMPTZ;

-- One Gmail connection per user.
CREATE UNIQUE INDEX ux_connected_accounts_user_provider ON connected_accounts (user_id, provider);
CREATE INDEX ix_email_messages_user_received ON email_messages (user_id, received_at DESC);
CREATE INDEX ix_mappings_email ON application_email_mappings (email_message_id);
