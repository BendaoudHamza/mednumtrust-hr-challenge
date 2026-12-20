-- Step 7: what the monitoring dashboard may read, and nothing else. Re-applied on every start (db/migrate.py).
--
-- The dashboard logs in as mnt_dashboard, which reads only the views of schema "monitoring". The views run with the
-- rights of their owner, so mnt_dashboard needs no right on app.* and has none: it never sees an answer, a generated
-- SQL query, a correction text, an employee or session id, nor any HRIS table. Only codes, counts and timings, plus
-- the first 200 characters of the question, which the dashboard passes through scan_output and cuts again.
-- migrate.check_dashboard verifies the result; the start fails otherwise.
CREATE SCHEMA IF NOT EXISTS monitoring;
REVOKE ALL ON SCHEMA monitoring FROM PUBLIC;
DROP VIEW IF EXISTS monitoring.requests, monitoring.guard_events, monitoring.cited_sources, monitoring.feedback,
  monitoring.learned_terms, monitoring.preferences;

-- One row per request.
CREATE VIEW monitoring.requests AS
SELECT i.message_id, i.created_at, i.role, i.route,
       i.refused, i.needs_clarification, i.failure IS NOT NULL AS failed,
       i.latency_ms, i.prompt_tokens, i.completion_tokens,
       left(i.question, 200) AS question_excerpt,
       inp.mode AS guardrails_mode,
       -- Stages of api/pipeline.py, in order.
       (t ->> 'memory_ms')::int AS memory_ms, (t ->> 'guard_ms')::int AS guard_ms, (t ->> 'prefs_ms')::int AS prefs_ms,
       (t ->> 'rewrite_ms')::int AS rewrite_ms, (t ->> 'route_ms')::int AS route_ms, (t ->> 'answer_ms')::int AS answer_ms,
       (t ->> 'output_guard_ms')::int AS output_guard_ms,
       -- Understanding: how the question was read.
       r ->> 'by' AS route_by, r ->> 'reason' AS route_reason, r ->> 'need' AS needed_fact,
       r ->> 'lang' AS lang, r ->> 'answer_lang' AS answer_lang,
       (m ->> 'follow_up')::boolean AS follow_up, m ->> 'rewritten_by' AS rewritten_by,
       (SELECT string_agg(y, ', ') FROM jsonb_array_elements_text(
          CASE WHEN jsonb_typeof(m -> 'entities' -> 'years') = 'array' THEN m -> 'entities' -> 'years' ELSE '[]' END) y) AS period,
       -- Database answers.
       d ->> 'status' AS sql_status,
       (SELECT string_agg(x, ', ') FROM jsonb_array_elements_text(
          CASE WHEN jsonb_typeof(q -> 'tables') = 'array' THEN q -> 'tables' ELSE '[]' END) x) AS sql_tables,
       coalesce((q ->> 'small_group')::boolean, false) AS small_group,
       (SELECT count(*) FROM jsonb_array_elements(sa) a)::int AS sql_attempts,
       (SELECT sum((a ->> 'generation_ms')::int) FROM jsonb_array_elements(sa) a)::int AS sql_generation_ms,
       (SELECT sum((a ->> 'execution_ms')::int) FROM jsonb_array_elements(sa) a)::int AS sql_execution_ms,
       (coalesce((q -> 'timings' ->> 'embed_ms')::int, 0) + coalesce((q -> 'timings' ->> 'rerank_ms')::int, 0)
        + coalesce((q -> 'timings' ->> 'tables_ms')::int, 0) + coalesce((q -> 'timings' ->> 'examples_ms')::int, 0))
         * (q IS NOT NULL)::int AS sql_retrieval_ms,
       -- Document answers.
       g ->> 'status' AS rag_status, left(g ->> 'refusal', 80) AS rag_refusal,
       (g -> 'retrieval' -> 'timings' ->> 'total_ms')::int AS retrieval_ms, (g ->> 'translate_ms')::int AS translate_ms,
       (SELECT count(*) FROM jsonb_array_elements(ga) a)::int AS rag_attempts,
       (SELECT sum((a ->> 'ms')::int) FROM jsonb_array_elements(ga) a)::int AS rag_generation_ms,
       g ? 'corrective' AS corrective_tried, g -> 'corrective' ->> 'skipped' AS corrective_skipped,
       (SELECT count(*) FROM jsonb_array_elements(
          CASE WHEN jsonb_typeof(g -> 'corrective' -> 'new_passages') = 'array' THEN g -> 'corrective' -> 'new_passages' ELSE '[]' END))::int
         AS corrective_new_passages,
       (SELECT max((s ->> 'score')::float) FROM jsonb_array_elements(gs) s) AS best_score,
       EXISTS (SELECT 1 FROM jsonb_array_elements(gs) s WHERE (s ->> 'current')::boolean IS FALSE) AS archived_retrieved,
       EXISTS (SELECT 1 FROM jsonb_array_elements(gs) s
               WHERE jsonb_typeof(s -> 'not_in_force') = 'array' AND jsonb_array_length(s -> 'not_in_force') > 0) AS not_in_force_retrieved,
       coalesce(jsonb_typeof(g -> 'band') = 'object', false) AS band_used,
       (SELECT count(*) FROM jsonb_array_elements(
          CASE WHEN jsonb_typeof(i.sources) = 'array' THEN i.sources ELSE '[]' END))::int AS cited_count,
       i.sql_row_count AS sql_rows    -- how many rows row-level security let through: a count, never the rows
FROM app.interactions i
CROSS JOIN LATERAL (SELECT coalesce(i.debug, '{}'::jsonb) AS d) x
CROSS JOIN LATERAL (SELECT d -> 'timings' AS t, d -> 'route' AS r, d -> 'memory' AS m, d -> 'nl2sql' AS q, d -> 'rag' AS g) y
CROSS JOIN LATERAL (SELECT CASE WHEN jsonb_typeof(q -> 'attempts') = 'array' THEN q -> 'attempts' ELSE '[]' END AS sa,
                           CASE WHEN jsonb_typeof(g -> 'attempts') = 'array' THEN g -> 'attempts' ELSE '[]' END AS ga,
                           CASE WHEN jsonb_typeof(g -> 'retrieval' -> 'selected') = 'array'
                                THEN g -> 'retrieval' -> 'selected' ELSE '[]' END AS gs) z
LEFT JOIN LATERAL (SELECT e ->> 'guardrails' AS mode
                   FROM jsonb_array_elements(CASE WHEN jsonb_typeof(i.guardrail_decisions) = 'array'
                                                  THEN i.guardrail_decisions ELSE '[]' END) e
                   WHERE e ->> 'stage' = 'input' LIMIT 1) inp ON true;

-- One row per guardrail decision: input guard, SQL checks, output guard. Codes only, never the text that was checked.
CREATE VIEW monitoring.guard_events AS
SELECT i.message_id, i.created_at, i.role, e ->> 'stage' AS stage, e ->> 'guardrails' AS mode,
       e ->> 'action' AS action, e ->> 'category' AS category, left(e ->> 'reason', 60) AS reason,
       (e ->> 'neutralized')::boolean AS neutralized,
       CASE WHEN e ->> 'stage' = 'sql' THEN
         CASE WHEN e ->> 'decision' = 'valid' THEN 'valid'
              WHEN e ->> 'decision' LIKE 'rejected (%' THEN 'rejected by the SQL validator'
              WHEN e ->> 'decision' LIKE 'refused by the database%' THEN 'refused by the database (RLS)'
              WHEN e ->> 'decision' LIKE 'refused:%' THEN 'refused by the access check'
              WHEN e ->> 'decision' LIKE 'error:%' THEN 'SQL error, given back to the model'
              ELSE 'no decision' END END AS sql_outcome,
       substring(e ->> 'decision' FROM '^rejected \(([a-z_]+)\)') AS sql_category,
       CASE WHEN e ->> 'decision' ~ '^rejected \([a-z_]+\): [a-z_]+$' THEN substring(e ->> 'decision' FROM ': ([a-z_]+)$')
            WHEN e ->> 'decision' ~ '^rejected \(' THEN 'hint'
            WHEN e ->> 'decision' LIKE 'refused: %' THEN left(substring(e ->> 'decision' FROM 10), 60) END AS sql_reason,
       (e ->> 'safe')::boolean AS output_safe,
       (SELECT string_agg(DISTINCT CASE WHEN f ~ '^[a-z_:]{1,40}$' THEN f ELSE 'other' END, ', ')
          FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(e -> 'findings') = 'array' THEN e -> 'findings' ELSE '[]' END) f)
         AS findings
FROM app.interactions i
CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN jsonb_typeof(i.guardrail_decisions) = 'array'
                                             THEN i.guardrail_decisions ELSE '[]' END) e;

-- One row per cited document, with what the index says of it now.
CREATE VIEW monitoring.cited_sources AS
SELECT i.message_id, i.created_at, i.route, s ->> 'source_id' AS source_id,
       doc.status AS doc_status, coalesce(doc.effective_from > app.reference_date(), false) AS not_in_force
FROM app.interactions i
CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN jsonb_typeof(i.sources) = 'array' THEN i.sources ELSE '[]' END) s
LEFT JOIN LATERAL (SELECT c.status, c.effective_from FROM app.doc_chunks c
                   WHERE c.source_id = s ->> 'source_id' LIMIT 1) doc ON true;

-- Feedback: the decision and its reason, never the correction text nor who wrote it.
CREATE VIEW monitoring.feedback AS
SELECT created_at, role, rating, decision, left(reason, 80) AS reason
FROM app.feedback;

-- Learned terms: the term and its scope, not its definition nor its author.
CREATE VIEW monitoring.learned_terms AS
SELECT created_at, kind, left(term, 60) AS term, scope, status, author_role
FROM app.knowledge_items;

-- Preferences: counts only.
CREATE VIEW monitoring.preferences AS
SELECT p.key AS setting, left(p.value #>> '{}', 20) AS value, count(*)::int AS people
FROM app.user_preferences u
CROSS JOIN LATERAL jsonb_each(CASE WHEN jsonb_typeof(u.preferences) = 'object' THEN u.preferences ELSE '{}' END) p
GROUP BY 1, 2;

GRANT USAGE ON SCHEMA monitoring TO mnt_dashboard;
GRANT SELECT ON ALL TABLES IN SCHEMA monitoring TO mnt_dashboard;
