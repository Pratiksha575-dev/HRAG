-- The text a document was indexed from, kept when it cannot be read from the stored file again in the same way:
-- paragraphs labelled by hand in a PDF, Word, Excel or PowerPoint file (the labels live in this text), or pictures
-- that the vision model described. Without it, re-cutting a document would lose those labels and descriptions.
ALTER TABLE document_files ADD COLUMN IF NOT EXISTS source_text text;
