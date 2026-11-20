-- Per-message metadata (citations, outcome, and the SERVER-SIDE ids of restricted departments so an
-- access request can be raised from a "restricted" reply without the client ever learning them).
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS meta jsonb;
CREATE INDEX IF NOT EXISTS chat_sessions_user_idx ON chat_sessions(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS chat_messages_session_idx ON chat_messages(session_id, created_at);
