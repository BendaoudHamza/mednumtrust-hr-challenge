-- Per-stage details of one answer: retrieval mode and scores, tables, SQL attempts, timings.
ALTER TABLE app.interactions ADD COLUMN debug jsonb NOT NULL DEFAULT '{}';

DROP VIEW app.interaction_log;
CREATE VIEW app.interaction_log AS
SELECT i.*, f.rating AS feedback_rating, f.correction AS feedback_correction
FROM app.interactions i
LEFT JOIN LATERAL (
  SELECT rating, correction FROM app.feedback
  WHERE message_id = i.message_id::text
  ORDER BY feedback_id DESC LIMIT 1
) f ON true;
