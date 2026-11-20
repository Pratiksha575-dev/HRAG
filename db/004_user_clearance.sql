-- Optional per-user clearance override. NULL = role default. Only ever RAISES an employee's level
-- inside their own department (cross-dept access still needs grants).
ALTER TABLE users ADD COLUMN IF NOT EXISTS clearance sensitivity;
