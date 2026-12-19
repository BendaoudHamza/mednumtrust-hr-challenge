-- Knowledge taught by users through /feedback. Rows are never deleted: a newer definition supersedes the old one.
CREATE TABLE app.knowledge_items (
  item_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind         text NOT NULL CHECK (kind IN ('definition', 'fact')),
  term         text,                                          -- as written by the author
  term_key     text,                                          -- folded, singular: used to find and to supersede
  content      text NOT NULL,
  scope        text NOT NULL CHECK (scope IN ('global', 'personal')),
  author_id    integer NOT NULL,
  author_role  text NOT NULL,
  status       text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded', 'disabled')),
  message_id   text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  embedding    vector(1024) NOT NULL,
  CHECK (scope = 'personal' OR author_role = 'hr_admin')      -- also enforced here, not only in Python
);
CREATE INDEX knowledge_items_active_idx ON app.knowledge_items (scope, author_id) WHERE status = 'active';
GRANT SELECT, INSERT ON app.knowledge_items TO mnt_api;
GRANT UPDATE (status) ON app.knowledge_items TO mnt_api;

-- What was decided about each feedback. A rejected correction is not kept: only its hash.
ALTER TABLE app.feedback ADD COLUMN decision text, ADD COLUMN reason text, ADD COLUMN correction_sha256 text;

DROP VIEW app.interaction_log;
CREATE VIEW app.interaction_log AS
SELECT i.*, f.rating AS feedback_rating, f.correction AS feedback_correction, f.decision AS feedback_decision,
       f.reason AS feedback_reason
FROM app.interactions i
LEFT JOIN LATERAL (
  SELECT rating, correction, decision, reason FROM app.feedback
  WHERE message_id = i.message_id::text
  ORDER BY feedback_id DESC LIMIT 1
) f ON true;
