-- Highest label found anywhere in the document (default level or any paragraph marker).
-- Used to hide documents holding confidential passages from employees in listings.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS max_level sensitivity NOT NULL DEFAULT 'internal';
