-- Accounts are created by headquarters only. Others ask for them; passwords set by headquarters can be made temporary.
ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password boolean NOT NULL DEFAULT false;
ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version integer NOT NULL DEFAULT 0;   -- bumped to end old sign-ins

CREATE TABLE IF NOT EXISTS account_requests (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  requested_by  uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  full_name     text NOT NULL,
  designation   text,
  username      text,                       -- suggestion; headquarters decides
  role          text NOT NULL CHECK (role IN ('employee', 'hod', 'director')),
  branch_id     uuid REFERENCES branches(id) ON DELETE CASCADE,
  dept_id       uuid REFERENCES departments(id) ON DELETE CASCADE,
  note          text,
  status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'approved', 'rejected')),
  decided_by    uuid REFERENCES users(id) ON DELETE SET NULL,
  decided_at    timestamptz,
  decision_note text,
  user_id       uuid REFERENCES users(id) ON DELETE SET NULL,   -- the account created on approval
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS account_requests_status_idx ON account_requests(status, created_at);
