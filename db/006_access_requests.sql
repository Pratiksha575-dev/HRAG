-- Link access requests to the chat reply that raised them and to the grant that approved them.
ALTER TABLE access_requests ADD COLUMN IF NOT EXISTS message_id uuid REFERENCES chat_messages(id) ON DELETE SET NULL;
ALTER TABLE access_requests ADD COLUMN IF NOT EXISTS grant_id   uuid REFERENCES grants(id);
ALTER TABLE access_requests ADD COLUMN IF NOT EXISTS decision_note text;
CREATE INDEX IF NOT EXISTS access_requests_target_idx ON access_requests(target_dept_id, status);
CREATE INDEX IF NOT EXISTS access_requests_requester_idx ON access_requests(requester_id, created_at DESC);
CREATE INDEX IF NOT EXISTS grants_grantor_idx ON grants(grantor_dept_id);
