-- Our own tables live in schema "app", without foreign keys to the HRIS tables:
-- scripts/load_postgres.py drops those with CASCADE on every start, and logs must survive it.

CREATE TABLE app.interactions (
  message_id           uuid PRIMARY KEY,
  created_at           timestamptz NOT NULL DEFAULT now(),   -- operational time, not business time
  session_id           text NOT NULL,
  employee_id          integer NOT NULL,
  role                 text NOT NULL,
  question             text NOT NULL,
  rewritten_question   text,
  route                text,                                 -- sql, documents, hybrid, clarify, refuse, stub
  retrieved            jsonb NOT NULL DEFAULT '[]',
  sources              jsonb NOT NULL DEFAULT '[]',
  sql                  text,
  sql_row_count        integer,                              -- the rows themselves are not logged
  answer               text NOT NULL,
  refused              boolean NOT NULL,
  needs_clarification  boolean NOT NULL,
  guardrail_decisions  jsonb NOT NULL DEFAULT '[]',
  model                text,
  prompt_tokens        integer,
  completion_tokens    integer,
  latency_ms           integer NOT NULL,
  failure              text                                  -- internal error, never sent to the user
);
CREATE INDEX interactions_session_idx ON app.interactions (session_id, created_at);
CREATE INDEX interactions_created_idx ON app.interactions (created_at);

CREATE TABLE app.feedback (
  feedback_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  created_at   timestamptz NOT NULL DEFAULT now(),
  message_id   text,                                         -- as received: feedback is never lost
  session_id   text NOT NULL,
  employee_id  integer NOT NULL,
  role         text NOT NULL,
  rating       integer,
  correction   text
);
CREATE INDEX feedback_message_idx ON app.feedback (message_id);

-- Monitoring view: one line per interaction with its latest feedback.
CREATE VIEW app.interaction_log AS
SELECT i.*, f.rating AS feedback_rating, f.correction AS feedback_correction
FROM app.interactions i
LEFT JOIN LATERAL (
  SELECT rating, correction FROM app.feedback
  WHERE message_id = i.message_id::text
  ORDER BY feedback_id DESC LIMIT 1
) f ON true;
