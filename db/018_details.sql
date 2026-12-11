-- Descriptions written in Administration. Units already have town and about (017); departments get a description too.
-- about_edited: someone typed the unit's details in the app, so importing a file again must not overwrite them.
ALTER TABLE departments ADD COLUMN IF NOT EXISTS about text;
ALTER TABLE branches ADD COLUMN IF NOT EXISTS about_edited boolean NOT NULL DEFAULT false;
