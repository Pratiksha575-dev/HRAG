-- Co-working: a department joins another department's project only when both sides agree.
--   invite   the owning department's management invites a department, which accepts or declines
--   request  another department asks to join a project its owner marked "open to co-working"
--   end      a record that co-working was ended, so both sides can be told
ALTER TABLE projects ADD COLUMN IF NOT EXISTS open_to_cowork boolean NOT NULL DEFAULT false;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS cowork_summary text;   -- all that others see besides name and owner

CREATE TABLE IF NOT EXISTS cowork_requests (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id    uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  dept_id       uuid NOT NULL REFERENCES departments(id) ON DELETE CASCADE,   -- the department that joins or joined
  kind          text NOT NULL CHECK (kind IN ('invite', 'request', 'end')),
  status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'accepted', 'declined', 'withdrawn', 'ended')),
  message       text,
  offer_level   sensitivity,                 -- other shareable project documents offered up to this level, if any
  created_by    uuid REFERENCES users(id) ON DELETE SET NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  decided_by    uuid REFERENCES users(id) ON DELETE SET NULL,
  decided_at    timestamptz,
  decision_note text,
  grant_id      uuid REFERENCES grants(id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS cowork_one_open ON cowork_requests(project_id, dept_id) WHERE status = 'open';

ALTER TABLE access_seen DROP CONSTRAINT IF EXISTS access_seen_box_check;
ALTER TABLE access_seen ADD CONSTRAINT access_seen_box_check CHECK (box IN ('mine', 'grants', 'cowork'));
INSERT INTO access_seen(user_id, box) SELECT id, 'cowork' FROM users ON CONFLICT DO NOTHING;
