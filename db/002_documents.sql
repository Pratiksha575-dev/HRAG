-- Phase 2: document bookkeeping + project uniqueness
ALTER TABLE documents ADD COLUMN IF NOT EXISTS chunk_count int NOT NULL DEFAULT 0;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS size_bytes  bigint;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS sha256      text;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS error       text;
CREATE INDEX IF NOT EXISTS documents_dept_idx    ON documents(dept_id);
CREATE INDEX IF NOT EXISTS documents_project_idx ON documents(project_id);
CREATE UNIQUE INDEX IF NOT EXISTS projects_owner_name_uq ON projects(owner_dept_id, lower(name));
