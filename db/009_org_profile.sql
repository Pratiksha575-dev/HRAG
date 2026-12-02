-- Names and titles shown by the app are data, not code: the organisation's name and the words it uses for its
-- layers, roles and privacy levels. Only overridden values are stored; defaults live in app/profile.py.
CREATE TABLE IF NOT EXISTS org_settings (
  key   text PRIMARY KEY,
  value text NOT NULL
);
