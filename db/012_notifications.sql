-- When a person last looked at "My requests" and at the grants, so that only what changed since is announced.
CREATE TABLE IF NOT EXISTS access_seen (
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  box     text NOT NULL CHECK (box IN ('mine', 'grants')),
  seen_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, box)
);

-- people who already have accounts have seen the history so far; accounts made later start from their creation
INSERT INTO access_seen(user_id, box)
SELECT u.id, v.box FROM users u CROSS JOIN (VALUES ('mine'), ('grants')) AS v(box)
ON CONFLICT DO NOTHING;

-- requests made for one project (a joint project) rather than from a restricted chat reply
CREATE INDEX IF NOT EXISTS access_requests_project_idx ON access_requests(project_id) WHERE project_id IS NOT NULL;
