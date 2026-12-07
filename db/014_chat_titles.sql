-- A person may rename their own conversation; without a name it is shown by its first question.
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS title text;
