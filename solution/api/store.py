"""Writes to the monitoring tables, with the mnt_api role."""
import os

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

pool = ConnectionPool(os.getenv("API_DATABASE_URL", ""), min_size=1, max_size=8, open=False,
                      timeout=5, check=ConnectionPool.check_connection)


def log_interaction(req, res, message_id, latency_ms):
    row = {
        "message_id": message_id, "session_id": req.session_id, "employee_id": req.user.employee_id,
        "role": req.user.role, "question": req.message, "rewritten_question": res.rewritten_question,
        "route": res.route, "retrieved": Jsonb([r.model_dump() for r in res.retrieved]),
        "sources": Jsonb([s.model_dump() for s in res.sources]), "sql": res.sql,
        "sql_row_count": len(res.sql_result.rows) if res.sql_result else None,
        "answer": res.answer, "refused": res.refused, "needs_clarification": res.needs_clarification,
        "guardrail_decisions": Jsonb(res.guardrail_decisions), "model": res.model,
        "prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens,
        "latency_ms": latency_ms, "failure": res.failure, "debug": Jsonb(res.debug),
    }
    columns = ", ".join(row)
    values = ", ".join(f"%({c})s" for c in row)
    with pool.connection() as con:
        con.execute(f"INSERT INTO app.interactions ({columns}) VALUES ({values})", row)


def save_feedback(req):
    with pool.connection() as con:
        con.execute("INSERT INTO app.feedback (message_id, session_id, employee_id, role, rating, correction) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (req.message_id, req.session_id, req.user.employee_id, req.user.role, req.rating, req.correction))


def ping():
    with pool.connection() as con:
        con.execute("SELECT 1")
