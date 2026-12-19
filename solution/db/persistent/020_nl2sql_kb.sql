-- NL2SQL knowledge base (README:87, 99-102). Filled by nl2sql/build_kb.py, rebuilt when its sources change.

CREATE TABLE app.kb_tables (
  table_name  text PRIMARY KEY,
  doc         jsonb NOT NULL            -- summary, purpose, keys, joins, columns, rules, entities, strong_entities
);

CREATE TABLE app.kb_examples (
  example_id  text PRIMARY KEY,
  question    text NOT NULL,
  sql         text NOT NULL,
  roles       text[] NOT NULL,          -- who may be answered with this query
  parts       jsonb NOT NULL            -- N, E, M, V, O and the paraphrases
);

-- Several embeddings per table (name, description, columns, entities) and per example (the "cloud").
CREATE TABLE app.kb_embeddings (
  owner_type  text NOT NULL CHECK (owner_type IN ('table', 'example')),
  owner_id    text NOT NULL,
  kind        text NOT NULL,
  content     text NOT NULL,
  embedding   vector(1024) NOT NULL
);
CREATE INDEX kb_embeddings_owner_idx ON app.kb_embeddings (owner_type, owner_id);

CREATE TABLE app.kb_meta (
  key    text PRIMARY KEY,
  value  jsonb NOT NULL                 -- fingerprint, rules, domain notes, calibrated thresholds
);

GRANT SELECT ON app.kb_tables, app.kb_examples, app.kb_embeddings, app.kb_meta TO mnt_api;
