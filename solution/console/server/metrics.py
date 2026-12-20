"""The six monitoring pages of the console, as JSON: the same figures as dashboard/pages.py, from the same queries.

Everything is read through dashboard.data (login mnt_dashboard, views of schema "monitoring" only: codes, counts and
timings). Question excerpts go through data.clean_question, as on the Streamlit dashboard. No HR table, no answer, no
generated query, no id leaves here.

A page is {"empty": bool, "tags": [...], "tiles": [...], "charts": [...], "tables": [...]}:
  tag   {"text", "kind": "success" | "warning" | "error" | "info" | "neutral"}
  tile  {"label", "value", "delta"?, "trend"?: "up_good" | "up_bad" | "neutral", "help"?}
  chart {"id", "title", "kind": "bars" | "time_bars" | "time_line" | "grouped_bars", "unit"?, "data": [{group, key, value}], "alt", "caption"?}
  table {"id", "title", "columns": [{"key", "header"}], "rows": [{key: value}], "caption"?}
"""

import math

import pandas as pd

from dashboard import data

from . import journey

P95_TARGET_MS = 8000
PERIODS = tuple(data.PERIODS)
PAGES = ("overview", "pipeline", "routes", "security", "rag", "learning")


def _py(value):
    """A JSON value: numpy and pandas types become plain Python, NaN and NaT become None."""
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.isoformat()
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def ms(value):
    return "–" if value is None or pd.isna(value) else f"{value / 1000:.1f} s" if value >= 1000 else f"{value:.0f} ms"


def share(part, whole):
    return "–" if not whole else f"{100 * part / whole:.1f} %"


def tile(label, value, delta=None, trend="neutral", help=None):
    out = {"label": label, "value": value, "trend": trend}
    if delta is not None:
        out["delta"] = delta
    if help:
        out["help"] = help
    return out


def bars(frame, label, value, chart_id, title, what, caption=None):
    """Horizontal bars, one group per category: the console gives each category its fixed color."""
    rows = [] if frame.empty else [{"group": str(k), "key": str(k), "value": _py(v)} for k, v in zip(frame[label], frame[value])]
    if not rows:
        alt = f"{what}: none in this period"
    else:
        alt = f"{what}: {rows[0]['group']} first with {rows[0]['value']}"
    out = {"id": chart_id, "title": title, "kind": "bars", "unit": value, "data": rows, "alt": alt}
    if caption:
        out["caption"] = caption
    return out


def table(table_id, title, columns, frame, caption=None):
    rows = [{k: _py(v) for k, v in row.items()} for row in frame.to_dict("records")] if len(frame) else []
    out = {"id": table_id, "title": title, "columns": [{"key": k, "header": h} for k, h in columns], "rows": rows}
    if caption:
        out["caption"] = caption
    return out


def _halves(requests):
    times = requests["created_at"]
    middle = times.min() + (times.max() - times.min()) / 2
    first, second = requests[times < middle], requests[times >= middle]
    return (first, second) if len(first) and len(second) else (None, None)


def status_tags(mode, error_rate, p95):
    """Guardrails mode, error rate, p95 against the 8 s target: the words carry the status, not only the color."""
    tags = []
    if mode == "yassir":
        tags.append({"text": "Guardrails: package", "kind": "success"})
    elif mode == "fallback":
        tags.append({"text": "Guardrails: fallback, development only", "kind": "error"})
    else:
        tags.append({"text": "Guardrails: unknown", "kind": "neutral"})
    rate = f"{100 * error_rate:.1f} %"
    if error_rate < 0.01:
        tags.append({"text": f"Error rate {rate}: normal", "kind": "success"})
    elif error_rate < 0.05:
        tags.append({"text": f"Error rate {rate}: to watch", "kind": "warning"})
    else:
        tags.append({"text": f"Error rate {rate}: high", "kind": "error"})
    if p95 is None:
        tags.append({"text": "p95: no request", "kind": "neutral"})
    elif p95 <= 0.8 * P95_TARGET_MS:
        tags.append({"text": f"p95 {ms(p95)}: within the 8 s target", "kind": "success"})
    elif p95 <= P95_TARGET_MS:
        tags.append({"text": f"p95 {ms(p95)}: close to the 8 s target", "kind": "warning"})
    else:
        tags.append({"text": f"p95 {ms(p95)}: above the 8 s target", "kind": "error"})
    tags.append({"text": "Read-only (mnt_dashboard)", "kind": "info"})
    return tags


def _page(**parts):
    return {"empty": False, "tags": [], "tiles": [], "charts": [], "tables": [], **parts}


def _empty(what):
    return {
        "empty": True,
        "message": f"No {what} in this period. Choose a longer period.",
        "tags": [],
        "tiles": [],
        "charts": [],
        "tables": [],
    }


# ------------------------------------------------------------------------------------------------------ pages
def overview(load):
    requests = load("requests")
    if requests.empty:
        return _empty("request")
    total = len(requests)
    latency = requests["latency_ms"]
    modes = requests["guardrails_mode"].dropna()
    latest = requests.sort_values("created_at")["guardrails_mode"].dropna()
    p95 = data.percentile(latency, 0.95)
    first, second = _halves(requests)
    trend = "vs the first half of the period"

    def change(f):
        return None if first is None else f(second) - f(first)

    errors = change(lambda r: 100 * r["failed"].sum() / len(r))
    p50_change = change(lambda r: data.percentile(r["latency_ms"], 0.5) or 0)
    p95_change = change(lambda r: data.percentile(r["latency_ms"], 0.95) or 0)
    tiles = [
        tile("Requests", f"{total:,}", None if first is None else f"{len(second) - len(first):+,} {trend}"),
        tile(
            "Error rate",
            share(requests["failed"].sum(), total),
            None if errors is None else f"{errors:+.1f} pt {trend}",
            "up_bad",
            "Requests that ended in an internal failure (exception or a model not ready).",
        ),
        tile(
            "Latency p50",
            ms(data.percentile(latency, 0.5)),
            None if p50_change is None else f"{p50_change / 1000:+.1f} s {trend}",
            "up_bad",
        ),
        tile("Latency p95", ms(p95), None if p95_change is None else f"{p95_change / 1000:+.1f} s {trend}", "up_bad"),
        tile("Refused", share(requests["refused"].sum(), total)),
        tile("Clarification asked", share(requests["needs_clarification"].sum(), total)),
        tile("Requests in fallback mode", f"{int(modes.eq('fallback').sum()):,}"),
    ]
    span = requests["created_at"].max() - requests["created_at"].min()
    bucket = "1min" if span <= pd.Timedelta(hours=2) else "1h" if span <= pd.Timedelta(days=3) else "1D"
    series = (
        requests.set_index("created_at")
        .resample(bucket)
        .agg(requests=("route", "size"), p95_s=("latency_ms", lambda v: v.quantile(0.95) / 1000 if len(v) else None))
        .reset_index()
    )
    series = series[series["requests"] > 0]
    per = {"1min": "minute", "1h": "hour", "1D": "day"}[bucket]
    charts = [
        {
            "id": "overview_requests",
            "title": f"Requests per {per}",
            "kind": "time_bars",
            "unit": "requests",
            "data": [{"group": "Requests", "key": _py(t), "value": _py(v)} for t, v in zip(series["created_at"], series["requests"])],
            "alt": f"Requests per {per}, {total} requests in this period",
        },
        {
            "id": "overview_p95",
            "title": f"p95 latency per {per}",
            "kind": "time_line",
            "unit": "s",
            "data": [
                {"group": "p95", "key": _py(t), "value": None if v is None or pd.isna(v) else round(float(v), 2)}
                for t, v in zip(series["created_at"], series["p95_s"])
            ],
            "alt": f"p95 latency per {per}; over the period {ms(p95)}",
        },
        bars(data.counts(requests["role"], "requests"), "value", "requests", "overview_roles", "Requests by role", "Requests by role"),
        bars(data.counts(modes, "requests"), "value", "requests", "overview_modes", "Guardrails mode", "Guardrails mode"),
    ]
    return _page(
        tags=status_tags(latest.iloc[-1] if len(latest) else None, requests["failed"].sum() / total, p95), tiles=tiles, charts=charts
    )


def pipeline(load):
    requests = load("requests")
    if requests.empty:
        return _empty("request")
    stages = data.stage_table(requests)
    calls = data.llm_calls(requests)
    answered = requests[requests["route"].isin(["sql", "doc", "hybrid"])]
    tiles = [
        tile(
            "LLM calls per question",
            f"{calls.mean():.2f}" if len(calls) else "–",
            help="Router, follow-up rewrite, translation of English questions, each SQL attempt and each document attempt.",
        ),
        tile(
            "LLM calls, answered questions",
            f"{data.llm_calls(answered).mean():.2f}" if len(answered) else "–",
            help="Only the questions routed to the database, the documents or both.",
        ),
        tile(
            "Prompt tokens per question",
            f"{requests['prompt_tokens'].dropna().mean():.0f}" if requests["prompt_tokens"].notna().any() else "–",
        ),
        tile(
            "SQL attempts per database question",
            f"{requests.loc[requests['sql_attempts'] > 0, 'sql_attempts'].mean():.2f}" if (requests["sql_attempts"] > 0).any() else "–",
        ),
    ]
    shown = stages.dropna(subset=["p95_ms"])
    stage_rows = []
    for _, row in shown.iterrows():
        stage_rows.append({"group": "p50", "key": row["stage"], "value": round(row["p50_ms"] / 1000, 3)})
        stage_rows.append({"group": "p95", "key": row["stage"], "value": round(row["p95_ms"] / 1000, 3)})
    slowest = shown.sort_values("p95_ms", ascending=False).iloc[0] if len(shown) else None
    distribution = calls.value_counts().sort_index().rename_axis("calls").reset_index(name="questions")
    distribution["calls"] = distribution["calls"].astype(str) + " call(s)"
    charts = [
        {
            "id": "pipeline_stages",
            "title": "Latency per stage",
            "kind": "grouped_bars",
            "unit": "s",
            "data": stage_rows,
            "caption": "Each stage over the requests that reached it. The answer stages (SQL, documents) only run for "
            "questions routed there.",
            "alt": "No stage in this period"
            if slowest is None
            else f"Latency per pipeline stage, slowest at p95: {slowest['stage']} ({ms(slowest['p95_ms'])})",
        },
        bars(distribution, "calls", "questions", "pipeline_calls", "LLM calls per question", "LLM calls per question"),
        bars(
            data.counts(requests["sql_status"], "questions"),
            "value",
            "questions",
            "pipeline_sql_status",
            "Database answers by outcome",
            "Database answers by outcome",
        ),
    ]
    stage_table = stages.assign(p50=stages["p50_ms"].map(ms), p95=stages["p95_ms"].map(ms), mean=stages["mean_ms"].map(ms))
    tables = [
        table(
            "pipeline_stage_table",
            "Latency per stage",
            [("stage", "Stage"), ("requests", "Requests"), ("p50", "p50"), ("p95", "p95"), ("mean", "Mean")],
            stage_table[["stage", "requests", "p50", "p95", "mean"]],
        )
    ]
    out = _page(tiles=tiles, charts=charts, tables=tables)
    out["diagram"] = journey.build(requests, load("guard_events"))
    return out


def routes(load):
    requests = load("requests")
    if requests.empty:
        return _empty("request")
    total = len(requests)
    clarify = requests[requests["route"].eq("clarify")]
    tiles = [
        tile("Clarifications asked", f"{len(clarify):,}"),
        tile(
            "Follow-ups",
            f"{int(requests['follow_up'].fillna(False).astype(bool).sum()):,}",
            help="Questions read as the continuation of an earlier one.",
        ),
        tile("Follow-ups rewritten by the model", f"{int(requests['rewritten_by'].eq('model').sum()):,}"),
        tile(
            "Routed by the model",
            share(requests["route_by"].eq("model").sum(), total),
            help="The rest is routed by rules, or stopped earlier by the input guard.",
        ),
    ]
    charts = [
        bars(data.counts(requests["route"], "requests"), "value", "requests", "routes_mix", "Route mix", "Route mix"),
        bars(
            data.counts(clarify["route_reason"], "questions"),
            "value",
            "questions",
            "routes_clarify",
            "Why a clarification was asked",
            "Clarification reasons",
        ),
    ]
    frames = data.frames(requests)
    frames["time"] = frames["time"].map(lambda t: None if pd.isna(t) else pd.Timestamp(t).strftime("%d/%m %H:%M:%S"))
    frames["passage_score"] = frames["passage_score"].map(lambda v: None if v is None or pd.isna(v) else f"{v:.2f}")
    tables = [
        table(
            "routes_frames",
            "Recent question frames",
            [
                ("time", "Time"),
                ("role", "Role"),
                ("question", "Question"),
                ("intent", "Intent (route)"),
                ("subject", "Subject (tables)"),
                ("period", "Period"),
                ("missing", "Missing piece"),
                ("decided_by", "Decided by"),
                ("passage_score", "Best passage score"),
            ],
            frames,
            caption=f"Questions are passed through the output guard (scan_output), masked again and cut to "
            f"{data.QUESTION_CHARS} characters.",
        )
    ]
    return _page(tiles=tiles, charts=charts, tables=tables)


def security(load):
    events = load("guard_events")
    requests = load("requests")
    if requests.empty:
        return _empty("request")
    entry = events[events["stage"].isin(["input", "rewritten input"])]
    sql = events[events["stage"].eq("sql")]
    output = events[events["stage"].isin(["output", "output sources"])]
    refused_input = entry[entry["action"].eq("refuse")]
    access = sql[sql["sql_outcome"].eq("refused by the access check")]
    rls = sql[sql["sql_outcome"].eq("refused by the database (RLS)")]
    unsafe = output[output["output_safe"].eq(False)]
    tiles = [
        tile("Input refusals", f"{len(refused_input):,}"),
        tile(
            "Neutralized inputs",
            f"{int(entry['neutralized'].fillna(False).astype(bool).sum()):,}",
            help="Allowed, after markup or external links were taken out.",
        ),
        tile("SQL refused by the access check", f"{len(access):,}"),
        tile("SQL refused by the database (RLS)", f"{len(rls):,}"),
        tile(
            "k-anonymity refusals",
            f"{int(requests['small_group'].fillna(False).astype(bool).sum()):,}",
            help="Statistics withheld because the group has fewer than 5 people.",
        ),
        tile("Output guard findings", f"{len(unsafe):,}"),
    ]
    rejected = sql[sql["sql_outcome"].isin(["rejected by the SQL validator", "refused by the access check"])]
    findings = unsafe["findings"].dropna().str.split(", ").explode() if len(unsafe) else pd.Series(dtype=str)
    charts = [
        bars(
            data.counts(refused_input["category"], "refusals"),
            "value",
            "refusals",
            "security_input",
            "Input guard refusals by category",
            "Input refusals",
        ),
        bars(
            data.counts(rejected["sql_reason"].fillna(rejected["sql_category"]), "queries"),
            "value",
            "queries",
            "security_sql_reasons",
            "Rejected or refused SQL by reason",
            "SQL reasons",
        ),
        bars(data.counts(sql["sql_outcome"], "checks"), "value", "checks", "security_sql", "SQL checks by outcome", "SQL checks"),
        bars(data.counts(findings, "answers"), "value", "answers", "security_output", "Output guard findings by type", "Output findings"),
        bars(
            data.counts(entry.loc[entry["action"].eq("clarify"), "category"], "questions"),
            "value",
            "questions",
            "security_clarify",
            "Input guard: clarification asked, by category",
            "Input clarifications",
        ),
    ]
    return _page(tiles=tiles, charts=charts)


def rag(load):
    requests = load("requests")
    cited = load("cited_sources")
    docs = requests[requests["rag_status"].notna()] if len(requests) else requests
    if docs.empty:
        return _empty("document answer")
    abstained = docs["rag_status"].isin(["not_found", "unchecked"])
    corrective = docs[docs["corrective_tried"].fillna(False).astype(bool)]
    tiles = [
        tile("Document answers", f"{len(docs):,}"),
        tile(
            "Abstentions",
            f"{int(abstained.sum()):,} ({share(abstained.sum(), len(docs))})",
            help="\"I cannot find this in the documents\": no passage good enough, or no answer passed the checks.",
        ),
        tile("CRAG-lite retries", f"{len(corrective):,}", help="One more search with glossary expansions before abstaining."),
        tile("Abstentions avoided", f"{int(corrective['rag_status'].eq('ok').sum()):,}", help="Retries that ended with an answer."),
        tile("Band rows chosen by code", f"{int(docs['band_used'].fillna(False).astype(bool).sum()):,}"),
        tile(
            "Cited archived",
            f"{int(cited['doc_status'].eq('archived').sum()) if len(cited) else 0:,}",
            help="Archived documents are never cited: an old version is answered from the document in force.",
        ),
        tile("Cited, not in force yet", f"{int(cited['not_in_force'].fillna(False).astype(bool).sum()) if len(cited) else 0:,}"),
        tile("Answers with an archived passage retrieved", f"{int(docs['archived_retrieved'].fillna(False).astype(bool).sum()):,}"),
        tile("Answers with a not-in-force passage retrieved", f"{int(docs['not_in_force_retrieved'].fillna(False).astype(bool).sum()):,}"),
    ]
    retries = corrective.assign(
        outcome=corrective["corrective_skipped"].fillna(
            corrective["corrective_new_passages"].gt(0).map({True: "new passages found", False: "no new passage"})
        )
    )
    outcome = (
        data.counts(retries["outcome"] + " → " + retries["rag_status"], "retries")
        if len(retries)
        else data.counts(pd.Series(dtype=str), "retries")
    )
    charts = [
        bars(
            data.counts(cited["source_id"], "citations").head(10) if len(cited) else data.counts(pd.Series(dtype=str), "citations"),
            "value",
            "citations",
            "rag_sources",
            "Top cited sources",
            "Top cited source",
        ),
        bars(data.counts(docs["rag_status"], "answers"), "value", "answers", "rag_status", "Document answers by outcome", "Outcomes"),
        bars(outcome, "value", "retries", "rag_crag", "CRAG-lite retries: what happened", "CRAG-lite retries"),
    ]
    return _page(tiles=tiles, charts=charts)


def learning(load):
    feedback = load("feedback")
    terms = load("learned_terms")
    preferences = load("preferences")
    decided = feedback["decision"].fillna("rating only") if len(feedback) else pd.Series(dtype=str)
    tiles = [
        tile("Feedback received", f"{len(feedback):,}"),
        tile("Corrections accepted", f"{int(decided.eq('accepted').sum()):,}"),
        tile("Corrections rejected", f"{int(decided.eq('rejected').sum()):,}"),
        tile("Learned terms", f"{len(terms):,}"),
        tile(
            "Stored preferences",
            f"{int(preferences['people'].sum()) if len(preferences) else 0:,}",
            help="Settings stored, all periods (one person may have several).",
        ),
    ]
    reasons = feedback.loc[decided.isin(["rejected", "ignored"]), "reason"] if len(feedback) else pd.Series(dtype=str)
    charts = [
        bars(data.counts(decided, "feedback"), "value", "feedback", "learn_decisions", "Feedback by decision", "Decisions"),
        bars(
            data.counts(reasons, "corrections"),
            "value",
            "corrections",
            "learn_reasons",
            "Why corrections were rejected or ignored",
            "Rejection reasons",
        ),
    ]
    shown_terms = terms.sort_values("created_at", ascending=False) if len(terms) else terms
    if len(shown_terms):
        shown_terms = shown_terms.assign(
            created_at=shown_terms["created_at"].map(lambda t: None if pd.isna(t) else pd.Timestamp(t).strftime("%d/%m %H:%M"))
        )
    term_columns = [c for c in ("created_at", "kind", "term", "scope", "status", "author_role") if c in terms.columns]
    headers = {"created_at": "Learned", "kind": "Kind", "term": "Term", "scope": "Scope", "status": "Status", "author_role": "Author role"}
    tables = [
        table(
            "learn_terms",
            "Learned terms",
            [(c, headers[c]) for c in term_columns],
            shown_terms[term_columns] if len(shown_terms) else shown_terms,
        ),
        table(
            "learn_prefs",
            "Preferences",
            [("setting", "Setting"), ("value", "Value"), ("people", "People")],
            preferences[[c for c in ("setting", "value", "people") if c in preferences.columns]] if len(preferences) else preferences,
        ),
    ]
    return _page(tiles=tiles, charts=charts, tables=tables)


BUILDERS = {"overview": overview, "pipeline": pipeline, "routes": routes, "security": security, "rag": rag, "learning": learning}


def page(name, period, load=None):
    """-> the JSON of one page. load(view, period) reads one monitoring view (default: dashboard.data.load)."""
    load = load or data.load
    if name not in BUILDERS:
        raise KeyError(name)
    if period not in data.PERIODS:
        raise ValueError(period)
    cache = {}

    def read(view):
        if view not in cache:
            cache[view] = load(view, period)
        return cache[view]

    return BUILDERS[name](read)
