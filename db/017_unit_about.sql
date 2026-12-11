-- Where a unit is and what it works on, shown in the explorer.
ALTER TABLE branches ADD COLUMN IF NOT EXISTS town text;
ALTER TABLE branches ADD COLUMN IF NOT EXISTS about text;
