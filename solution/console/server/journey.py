"""The pipeline diagram of the console's Pipeline page: p50 / p95 per stage, and the path of one recent question.

Read from the monitoring views only (monitoring.requests and monitoring.guard_events, login mnt_dashboard): codes,
counts and timings. The one piece of text is the question excerpt, masked by dashboard.data.clean_question as everywhere
else; route reasons go through it too. No message id, session id, answer or SQL query is returned: a journey is
picked by its position in the list.

Stages, in the order of api/pipeline.py:
  normalize -> input_guard -> understanding (+ memory) -> router -> nl2sql | rag | other (clarify, refuse, policy...)
  -> database (+ RLS) | documents -> output_guard -> answer
"""

import functools
import math

import pandas as pd

from dashboard import data

# id -> columns of monitoring.requests whose sum is the time of the stage.
NODES = {
    "normalize": ("memory_ms",),
    "input_guard": ("guard_ms",),
    "understanding": ("prefs_ms", "rewrite_ms"),
    "router": ("route_ms",),
    "nl2sql": ("sql_retrieval_ms", "sql_generation_ms"),
    "rag": ("translate_ms", "rag_generation_ms"),
    "other": ("answer_ms",),
    "database": ("sql_execution_ms",),
    "documents": ("retrieval_ms",),
    "output_guard": ("output_guard_ms",),
    "answer": ("latency_ms",),
}
JOURNEYS = 25
REASON_CHARS = 40


# The persona of one question, in the words a jury reads (no role code on screen).
ROLE_LABEL = {"employee": "Salarié", "manager": "Manager", "hr_admin": "RH"}


def _num(value):
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(value) else value


def _text(value):
    return value if isinstance(value, str) and value.strip() else None


def _int(value):
    value = _num(value)
    return None if value is None else int(value)


def _ms(row, node):
    values = [_num(row.get(c)) for c in NODES[node]]
    values = [v for v in values if v is not None]
    return int(sum(values)) if values else None


def _events(guard_events):
    """message id -> its guardrail decisions, oldest first. The id stays here."""
    if guard_events is None or guard_events.empty:
        return {}
    found = {}
    for event in guard_events.to_dict("records"):  # one pass: a groupby per message is slow
        found.setdefault(event.get("message_id"), []).append(event)
    return found


@functools.lru_cache(maxsize=512)
def _reason(text):
    """A route reason as it may be shown: masked like a question (few distinct values, so cached), then cut."""
    return data.clean_question(text)[:REASON_CHARS]


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def path(row, events):
    """-> [(node, ms, decision)] in pipeline order, for the stages this request went through."""
    route = _text(row.get("route")) or "unknown"
    inputs = [e for e in events if e.get("stage") in ("input", "rewritten input")]
    refused_input = next((e for e in inputs if e.get("action") in ("refuse", "clarify")), None)
    steps = [("normalize", _ms(row, "normalize"), "session · normalized")]
    if inputs:
        decision = (
            f"{refused_input['action']} · {refused_input.get('category') or 'no category'}"
            if refused_input
            else "allow" + (" · neutralized" if any(e.get("neutralized") for e in inputs) else "")
        )
    else:
        decision = "no decision logged"
    steps.append(("input_guard", _ms(row, "input_guard"), decision))
    # Stopped at the input guard: routed "by guard", or refused / clarified with no routing time.
    stopped = refused_input is not None and (
        row.get("route_by") == "guard" or (route in ("refuse", "clarify") and _num(row.get("route_ms")) is None)
    )
    if not stopped:
        lang = _text(row.get("lang"))
        if row.get("follow_up") is True:
            how = (_text(row.get("rewritten_by")) or "rewritten").split(" (")[0]
            understood = f"follow-up · {how}"
        else:
            understood = "new question"
        steps.append(("understanding", _ms(row, "understanding"), understood + (f" · {lang}" if lang else "")))
        reason = _reason(_text(row.get("route_reason")) or "")
        steps.append(
            ("router", _ms(row, "router"), f"{route} · by {_text(row.get('route_by')) or '?'}" + (f" · {reason}" if reason else ""))
        )
    sql = route in ("sql", "hybrid") and not stopped
    doc = route in ("doc", "hybrid") and not stopped
    if sql:
        attempts = _int(row.get("sql_attempts")) or 0
        outcomes = [e.get("sql_outcome") for e in events if e.get("stage") == "sql" and _text(e.get("sql_outcome"))]
        checked = ", ".join(dict.fromkeys(outcomes)) or "no query"
        steps.append(("nl2sql", _ms(row, "nl2sql"), f"{_plural(attempts, 'attempt')} · validator: {checked}"))
        status = _text(row.get("sql_status")) or "no status"
        rows = _int(row.get("sql_rows"))
        rls = "refused by the database (RLS)" in outcomes
        detail = (
            f"{status}"
            + (f" · {_plural(rows, 'row')}" if rows is not None else "")
            + (" · RLS refused" if rls else "")
            + (" · small group (k-anonymity)" if row.get("small_group") is True else "")
        )
        if _num(row.get("sql_execution_ms")) or rows is not None or status in ("ok", "empty"):
            steps.append(("database", _ms(row, "database"), detail))
    if doc:
        attempts = _int(row.get("rag_attempts")) or 0
        status = _text(row.get("rag_status")) or "no status"
        retry = " · CRAG retry" if row.get("corrective_tried") is True else ""
        steps.append(("rag", _ms(row, "rag"), f"{_plural(attempts, 'attempt')} · {status}{retry}"))
        cited = _int(row.get("cited_count")) or 0
        score = _num(row.get("best_score"))
        flags = (" · archived seen" if row.get("archived_retrieved") is True else "") + (
            " · not in force seen" if row.get("not_in_force_retrieved") is True else ""
        )
        steps.append(
            ("documents", _ms(row, "documents"), f"{cited} cited" + (f" · best score {score:.2f}" if score is not None else "") + flags)
        )
    if not sql and not doc:
        steps.append(("other", _ms(row, "other"), route if not stopped else f"{route} · stopped by the input guard"))
    outputs = [e for e in events if e.get("stage") == "output"]
    if outputs or _num(row.get("output_guard_ms")) is not None:
        unsafe = [e for e in outputs if e.get("output_safe") is False]
        findings = ", ".join(dict.fromkeys(str(e.get("findings")) for e in unsafe if _text(e.get("findings"))))
        steps.append(("output_guard", _ms(row, "output_guard"), ("findings: " + (findings or "unsafe")) if unsafe else "safe"))
    final = outcome(row)
    sql_ok = _text(row.get("sql_status")) in ("ok", "empty")
    doc_ok = _text(row.get("rag_status")) == "ok"
    if final == "answered" and (sql or doc) and not ((sql and sql_ok) or (doc and doc_ok)):
        status = _text(row.get("sql_status")) if sql else _text(row.get("rag_status"))
        final = f"no answer · {status or 'no result'}"
    steps.append(("answer", _int(row.get("latency_ms")), final))
    return steps


def outcome(row):
    if row.get("failed") is True:
        return "failure"
    if row.get("refused") is True:
        return "refused"
    if row.get("needs_clarification") is True:
        return "clarification"
    return "answered"


def build(requests, guard_events):
    """-> {"stages": {node: {p50, p95, count}}, "journeys": [...]} for the Pipeline page."""
    events = _events(guard_events)
    seen = {node: [] for node in NODES}
    journeys = []
    if requests is not None and not requests.empty:
        ordered = requests.sort_values("created_at", ascending=False)
        for i, row in enumerate(ordered.to_dict("records")):
            steps = path(row, events.get(row.get("message_id"), []))
            for node, value, _ in steps:
                if value is not None:
                    seen[node].append(value)
            if i < JOURNEYS:
                created = row.get("created_at")
                journeys.append(
                    {
                        "time": None if created is None or pd.isna(created) else pd.Timestamp(created).isoformat(),
                        "role": ROLE_LABEL.get(_text(row.get("role")), "Autre"),
                        "question": data.clean_question(row.get("question_excerpt")) or "–",
                        "route": _text(row.get("route")) or "unknown",
                        "outcome": outcome(row),
                        "total_ms": _int(row.get("latency_ms")),
                        "steps": [{"node": node, "ms": value, "decision": decision} for node, value, decision in steps],
                    }
                )
    stages = {}
    for node, values in seen.items():
        stages[node] = {"count": len(values), "p50": data.percentile(values, 0.5), "p95": data.percentile(values, 0.95)}
    return {"stages": stages, "journeys": journeys}
