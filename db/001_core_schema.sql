-- HRAG core schema (PostgreSQL 13+, no extensions required).
-- Embeddings are stored as float32 bytea and ranked in the app (numpy); at this scale
-- (thousands of chunks per leaf) that is fast and avoids installing pgvector on Windows.
-- gen_random_uuid() is built into PostgreSQL 13+.

-- ---------- Organization -------------------------------------------------
CREATE TABLE branches (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name        text NOT NULL UNIQUE,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- A department is a LEAF NODE. Each one owns an isolated RAG schema.
CREATE TABLE departments (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  branch_id   uuid NOT NULL REFERENCES branches(id),
  name        text NOT NULL,
  rag_schema  text UNIQUE,                    -- filled by provision_leaf()
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (branch_id, name)
);

-- ---------- Users --------------------------------------------------------
CREATE TYPE user_role AS ENUM ('employee', 'hod', 'director', 'hq');

CREATE TABLE users (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  username      text NOT NULL UNIQUE,
  full_name     text,
  password_hash text NOT NULL,                -- argon2id
  role          user_role NOT NULL,
  branch_id     uuid REFERENCES branches(id), -- NULL only for hq
  dept_id       uuid REFERENCES departments(id),
  is_active     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (
    (role = 'hq'       AND branch_id IS NULL AND dept_id IS NULL) OR
    (role = 'director' AND branch_id IS NOT NULL AND dept_id IS NULL) OR
    (role IN ('employee','hod') AND branch_id IS NOT NULL AND dept_id IS NOT NULL)
  )
);
-- at most one active HOD per department
CREATE UNIQUE INDEX one_hod_per_dept ON users(dept_id) WHERE role = 'hod' AND is_active;

-- ---------- Projects & documents ----------------------------------------
CREATE TABLE projects (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  external_id   text,                         -- e.g. World Bank P-number
  name          text NOT NULL,
  owner_dept_id uuid NOT NULL REFERENCES departments(id),
  description   text,
  created_at    timestamptz NOT NULL DEFAULT now()
);
-- Inter-cluster projects: other departments that take part in a project
CREATE TABLE project_departments (
  project_id uuid REFERENCES projects(id) ON DELETE CASCADE,
  dept_id    uuid REFERENCES departments(id),
  PRIMARY KEY (project_id, dept_id)
);

CREATE TYPE sensitivity AS ENUM ('public', 'internal', 'confidential');

CREATE TABLE documents (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dept_id       uuid NOT NULL REFERENCES departments(id),
  project_id    uuid REFERENCES projects(id),
  filename      text NOT NULL,
  doc_type      text,
  default_level sensitivity NOT NULL DEFAULT 'internal',
  shareable     boolean NOT NULL DEFAULT true,   -- false = dept-only
  uploaded_by   uuid REFERENCES users(id),
  status        text NOT NULL DEFAULT 'pending', -- pending|indexed|failed
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- ---------- Sharing: revocable grants -----------------------------------
CREATE TABLE grants (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  grantor_dept_id uuid NOT NULL REFERENCES departments(id),
  grantee_type    text NOT NULL CHECK (grantee_type IN ('dept','branch')),
  grantee_id      uuid NOT NULL,              -- departments.id or branches.id
  project_id      uuid REFERENCES projects(id),   -- NULL = all shareable content
  max_level       sensitivity NOT NULL DEFAULT 'internal',
  expires_at      timestamptz,
  created_by      uuid NOT NULL REFERENCES users(id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  revoked_at      timestamptz,
  revoked_by      uuid REFERENCES users(id)
);
CREATE INDEX grants_active_idx ON grants(grantee_type, grantee_id) WHERE revoked_at IS NULL;

-- Shown when a user hits "restricted" and asks for access
CREATE TABLE access_requests (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  requester_id  uuid NOT NULL REFERENCES users(id),
  target_dept_id uuid NOT NULL REFERENCES departments(id),
  project_id    uuid REFERENCES projects(id),
  question      text,
  status        text NOT NULL DEFAULT 'open',  -- open|approved|denied
  decided_by    uuid REFERENCES users(id),
  created_at    timestamptz NOT NULL DEFAULT now(),
  decided_at    timestamptz
);

-- ---------- Chat & audit -------------------------------------------------
CREATE TABLE chat_sessions (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE chat_messages (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id uuid NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
  role       text NOT NULL CHECK (role IN ('user','assistant')),
  content    text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE audit_log (
  id          bigserial PRIMARY KEY,
  at          timestamptz NOT NULL DEFAULT now(),
  user_id     uuid REFERENCES users(id),
  action      text NOT NULL,                 -- query|upload|grant|revoke|login|denied...
  scope       jsonb,                         -- effective scopes used
  chunk_ids   jsonb,                         -- chunks put into the prompt
  detail      jsonb
);

-- ---------- Per-leaf isolated RAG store ----------------------------------
-- embedding = little-endian float32 vector (dimension set by the embedding model).
CREATE OR REPLACE FUNCTION provision_leaf(p_dept uuid) RETURNS text AS $$
DECLARE s text := 'leaf_' || replace(p_dept::text, '-', '');
BEGIN
  EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', s);
  EXECUTE format($f$
    CREATE TABLE IF NOT EXISTS %I.chunks (
      id          bigserial PRIMARY KEY,
      document_id uuid NOT NULL,
      project_id  uuid,
      ordinal     int  NOT NULL,
      content     text NOT NULL,
      level       sensitivity NOT NULL DEFAULT 'internal',
      shareable   boolean NOT NULL DEFAULT true,
      embedding   bytea,
      tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
    )$f$, s);
  EXECUTE format('CREATE INDEX IF NOT EXISTS chunks_tsv_idx ON %I.chunks USING gin (tsv)', s);
  EXECUTE format('CREATE INDEX IF NOT EXISTS chunks_proj_idx ON %I.chunks (project_id)', s);
  UPDATE departments SET rag_schema = s WHERE id = p_dept;
  RETURN s;
END $$ LANGUAGE plpgsql;

-- Auto-provision on department creation so "add more depts" just works
CREATE OR REPLACE FUNCTION trg_provision_leaf() RETURNS trigger AS $$
BEGIN PERFORM provision_leaf(NEW.id); RETURN NEW; END $$ LANGUAGE plpgsql;
CREATE TRIGGER departments_provision AFTER INSERT ON departments
  FOR EACH ROW EXECUTE FUNCTION trg_provision_leaf();
