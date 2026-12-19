-- Document index, loaded by rag/load.py from the JSONL files of the ingestion (solution/ingestion/out by default).
-- Rebuilt from those files: never written by the API (mnt_api reads only).
CREATE EXTENSION IF NOT EXISTS unaccent;      -- the scanned agreement has no accents after OCR

CREATE TABLE app.doc_chunks (
  chunk_id       text PRIMARY KEY,
  source_id      text NOT NULL,            -- path under data/sharepoint, checked by core.corpus at load time
  strategy       text NOT NULL,            -- chunking strategy: several can be loaded side by side and compared
  position       integer,
  locator        text NOT NULL,            -- "p. 2", "section 3.1": shown with the citation
  title          text,
  section        text,
  text           text NOT NULL,
  lang           text,
  version        text,
  status         text NOT NULL,            -- published | archived (manifest)
  doc_type       text,
  extraction     text,
  modified       date,
  superseded_by  text,
  page           integer,
  is_table       boolean NOT NULL DEFAULT false,
  content_hash   text NOT NULL,            -- unchanged hash: the embedding is kept
  prev_chunk_id  text,
  next_chunk_id  text,
  n_tokens       integer,
  fts            tsvector NOT NULL,        -- French full text over title, section and text, without accents
  embedding      vector(1024) NOT NULL,    -- bge-m3 over title, section and text
  loaded_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX doc_chunks_fts_idx ON app.doc_chunks USING gin (fts);
CREATE INDEX doc_chunks_strategy_idx ON app.doc_chunks (strategy, status);

-- Tables extracted from the documents (structured_tables.jsonl), whole: "Idem" cells resolved, currencies kept.
CREATE TABLE app.doc_tables (
  table_id      text PRIMARY KEY,
  source_id     text NOT NULL,
  locator       text,
  page          integer,
  title         text,
  status        text,
  content_hash  text NOT NULL,
  data          jsonb NOT NULL,           -- the record as received
  loaded_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX doc_tables_source_idx ON app.doc_tables (source_id);

GRANT SELECT ON app.doc_chunks, app.doc_tables TO mnt_api;
