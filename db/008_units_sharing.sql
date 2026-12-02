-- NIART: a flexible tree of organisational units, project teams, partner sharing and person grants.
-- `branches` is the unit table: headquarters (root), research clusters and laboratories. Departments are the
-- leaves and keep their private stores; departments.branch_id is the parent unit.
ALTER TABLE branches ADD COLUMN IF NOT EXISTS parent_id uuid REFERENCES branches(id);
ALTER TABLE branches ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'laboratory';
ALTER TABLE branches ADD COLUMN IF NOT EXISTS code text;
ALTER TABLE branches DROP CONSTRAINT IF EXISTS branches_kind_check;
ALTER TABLE branches ADD CONSTRAINT branches_kind_check CHECK (kind IN ('headquarters', 'cluster', 'laboratory'));
CREATE INDEX IF NOT EXISTS branches_parent_idx ON branches(parent_id);

-- a department that may read the activity log of the whole organisation (Internal Audit)
ALTER TABLE departments ADD COLUMN IF NOT EXISTS audit_wide boolean NOT NULL DEFAULT false;

ALTER TABLE users ADD COLUMN IF NOT EXISTS designation text;      -- job title only; never decides access

-- project teams: a Principal Investigator or a cleared member reads confidential content of that project
CREATE TABLE IF NOT EXISTS project_members (
  project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role       text NOT NULL DEFAULT 'member' CHECK (role IN ('pi', 'member')),
  cleared    boolean NOT NULL DEFAULT false,
  added_by   uuid REFERENCES users(id) ON DELETE SET NULL,
  added_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project_id, user_id)
);
CREATE INDEX IF NOT EXISTS project_members_user_idx ON project_members(user_id);

-- grants may now target a person as well as a department or a unit
ALTER TABLE grants DROP CONSTRAINT IF EXISTS grants_grantee_type_check;
ALTER TABLE grants ADD CONSTRAINT grants_grantee_type_check CHECK (grantee_type IN ('dept', 'branch', 'user'));

-- "share with project partners"
ALTER TABLE documents ADD COLUMN IF NOT EXISTS partner_shared boolean NOT NULL DEFAULT false;

DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT rag_schema FROM departments WHERE rag_schema IS NOT NULL LOOP
    EXECUTE format('ALTER TABLE %I.chunks ADD COLUMN IF NOT EXISTS partner_shared boolean NOT NULL DEFAULT false', r.rag_schema);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION provision_leaf(p_dept uuid) RETURNS text AS $$
DECLARE s text := 'leaf_' || replace(p_dept::text, '-', '');
BEGIN
  EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', s);
  EXECUTE format($f$
    CREATE TABLE IF NOT EXISTS %I.chunks (
      id             bigserial PRIMARY KEY,
      document_id    uuid NOT NULL,
      project_id     uuid,
      ordinal        int  NOT NULL,
      content        text NOT NULL,
      level          sensitivity NOT NULL DEFAULT 'internal',
      shareable      boolean NOT NULL DEFAULT true,
      partner_shared boolean NOT NULL DEFAULT false,
      embedding      bytea,
      tsv            tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
    )$f$, s);
  EXECUTE format('CREATE INDEX IF NOT EXISTS chunks_tsv_idx ON %I.chunks USING gin (tsv)', s);
  EXECUTE format('CREATE INDEX IF NOT EXISTS chunks_proj_idx ON %I.chunks (project_id)', s);
  UPDATE departments SET rag_schema = s WHERE id = p_dept;
  RETURN s;
END $$ LANGUAGE plpgsql;
