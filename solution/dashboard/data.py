"""What the monitoring dashboard reads, and the few figures it computes. No Streamlit here (tested with pytest).

The dashboard logs in as mnt_dashboard, which reads only the views of schema monitoring (db/monitoring/010_views.sql):
codes, counts and timings, never an answer, a generated query, an id or an HRIS table. migrate.check_dashboard refuses
to start the database otherwise. The question excerpts go through scan_output, a second masking pass and a cut.
"""
import re

import pandas as pd
import psycopg

from api import no_echo, safety
from core import secrets

VIEWS = ("requests", "guard_events", "cited_sources", "feedback", "learned_terms", "preferences")
# Time filter: label -> SQL interval (None: everything).
PERIODS = {"1 h": "1 hour", "24 h": "24 hours", "7 days": "7 days", "All": None}
QUESTION_CHARS = 80

# Pipeline stages, in the order of api/pipeline.py: (label, column of monitoring.requests).
STAGES = [
    ("Session and normalization", "memory_ms"),
    ("Input guard", "guard_ms"),
    ("Preferences", "prefs_ms"),
    ("Understanding (follow-up rewrite)", "rewrite_ms"),
    ("Router", "route_ms"),
    ("SQL: schema and examples search", "sql_retrieval_ms"),
    ("SQL: generation (LLM)", "sql_generation_ms"),
    ("SQL: execution", "sql_execution_ms"),
    ("Documents: translation (LLM)", "translate_ms"),
    ("Documents: retrieval", "retrieval_ms"),
    ("Documents: generation (LLM)", "rag_generation_ms"),
    ("Output guard", "output_guard_ms"),
]

# Second pass after scan_output, whatever the guardrails mode: the fallback output guard masks less.
_MASKS = [
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),                                  # e-mail
    re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}\s?[A-Z0-9]{1,4}\b"),  # IBAN
    re.compile(r"(?<!\d)(?:\+?\d[\s.-]?){8,}\d(?!\d)"),                       # phone, national id, any long number
]
MASK = "[masqué]"


def connect():
    return psycopg.connect(secrets.url("dashboard"), autocommit=True)


def load(view, period="All"):
    """-> DataFrame of one monitoring view, restricted to the period when the view has a time."""
    if view not in VIEWS:
        raise ValueError(view)
    interval = PERIODS[period]
    query = f"SELECT * FROM monitoring.{view}"
    params = ()
    if interval and view != "preferences":
        query += " WHERE created_at >= now() - %s::interval"
        params = (interval,)
    with connect() as con:
        cur = con.execute(query, params)
        return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])


def clean_question(text):
    """A question as the dashboard may show it: no personal value, no markup, short."""
    if not isinstance(text, str) or not text.strip():
        return ""
    scanned = safety.scan_output(text, None, {"employee_id": 0, "role": "employee"}, sensitive_values=[])
    shown = scanned.get("redacted_text") or (MASK if not scanned.get("safe") else text)
    for pattern in _MASKS:
        shown = pattern.sub(MASK, shown)
    shown = " ".join(no_echo.clean(shown).split())
    return shown if len(shown) <= QUESTION_CHARS else shown[:QUESTION_CHARS - 1].rstrip() + "…"


def llm_calls(requests):
    """Model calls per request: router, follow-up rewrite, translation, each SQL and each document attempt."""
    if requests.empty:
        return pd.Series(dtype=int)
    calls = (requests["route_by"].eq("model").astype(int)
             + requests["rewritten_by"].eq("model").astype(int)
             + requests["translate_ms"].fillna(0).gt(0).astype(int)
             + requests["sql_attempts"].fillna(0).astype(int)
             + requests["rag_attempts"].fillna(0).astype(int))
    return calls


def percentile(values, q):
    values = pd.to_numeric(pd.Series(values), errors="coerce").dropna()
    return float(values.quantile(q)) if len(values) else None


def stage_table(requests):
    """p50, p95, mean and count per pipeline stage, over the requests that went through it."""
    rows = []
    for label, column in STAGES:
        values = pd.to_numeric(requests.get(column, pd.Series(dtype=float)), errors="coerce").dropna()
        if column in ("sql_retrieval_ms", "sql_generation_ms", "sql_execution_ms", "translate_ms", "retrieval_ms",
                      "rag_generation_ms"):
            values = values[values > 0]         # only the requests that reached this stage
        rows.append({"stage": label, "requests": len(values),
                     "p50_ms": percentile(values, 0.5), "p95_ms": percentile(values, 0.95),
                     "mean_ms": float(values.mean()) if len(values) else None})
    return pd.DataFrame(rows)


def frames(requests, limit=50):
    """How the latest questions were understood: intent, subject, period, missing piece, how it was decided."""
    if requests.empty:
        return pd.DataFrame(columns=["time", "role", "question", "intent", "subject", "period", "missing",
                                     "decided_by", "passage_score"])
    latest = requests.sort_values("created_at", ascending=False).head(limit)
    missing = latest["needed_fact"].where(latest["needed_fact"].notna(),
                                          latest["route_reason"].where(latest["route"].eq("clarify")))
    return pd.DataFrame({
        "time": latest["created_at"],
        "role": latest["role"],
        "question": latest["question_excerpt"].map(clean_question),
        "intent": latest["route"],
        "subject": latest["sql_tables"],
        "period": latest["period"].replace("", None),
        "missing": missing,
        "decided_by": latest["route_by"],
        "passage_score": latest["best_score"],
    })


def counts(series, name="count"):
    """Value counts as a two-column frame, largest first."""
    series = series.dropna()
    if series.empty:
        return pd.DataFrame(columns=["value", name])
    out = series.value_counts().rename_axis("value").reset_index(name=name)
    out["value"] = out["value"].astype(str)
    return out
