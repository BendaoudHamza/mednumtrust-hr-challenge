-- Document index, step 4b.
-- effective_from: date a document starts to apply (ingestion, one per document). Later than the reference date = not in force.
-- access: who may read the passage. "all" (every employee), "managers" (managers and HR), "hr" (HR only).
--   No document of the current corpus is restricted (manifest and texts checked, 2026-12-19): all rows are "all".
--   Filtered in SQL before any ranking (rag/retrieve.py).
-- embed_hash: hash of what is embedded (title, section, text). content_hash covers the text only, so a new title
--   would otherwise keep an old embedding.
ALTER TABLE app.doc_chunks
  ADD COLUMN effective_from date,
  ADD COLUMN access text NOT NULL DEFAULT 'all' CONSTRAINT doc_chunks_access_check CHECK (access IN ('all', 'managers', 'hr')),
  ADD COLUMN embed_hash text;
ALTER TABLE app.doc_tables
  ADD COLUMN access text NOT NULL DEFAULT 'all' CONSTRAINT doc_tables_access_check CHECK (access IN ('all', 'managers', 'hr'));
