-- Keep the uploaded file so a person who may read ALL of it can download it. The owning department can mark a
-- document view-only. Documents loaded before this have no stored original.
CREATE TABLE IF NOT EXISTS document_files (
  document_id uuid PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
  content     bytea NOT NULL
);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS view_only boolean NOT NULL DEFAULT false;
