-- Notes the model took while reading a long document, kept so the next request for a summary does not read it again.
-- The key is a hash of the exact text read, so a note can only be looked up by someone who already holds that text
-- (the scope filter decides which text that is). Rows go when their document goes.
CREATE TABLE IF NOT EXISTS summary_cache (
    key         text PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    summary     text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
