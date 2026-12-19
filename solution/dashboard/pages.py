"""The six pages of the monitoring dashboard. Each reads the monitoring views through dashboard.data only."""
import pandas as pd
import streamlit as st

from dashboard import data


@st.cache_data(ttl=10, show_spinner="Reading the monitoring views…")
def view(name, period):
    return data.load(name, period)


def period():
    return st.session_state.get("period") or "24 h"


def read(name):
    """One view for the chosen period, or an on-page error that names no connection detail."""
    try:
        return view(name, period())
    except Exception as exc:        # never show the exception text: it may hold a host or a login name
        st.error(f"Cannot read the monitoring view {name} ({type(exc).__name__}). Is the database up?",
                 icon=":material/error:")
        st.stop()


def ms(value):
    return "–" if value is None or pd.isna(value) else f"{value / 1000:.1f} s" if value >= 1000 else f"{value:.0f} ms"


def share(part, whole):
    return "–" if not whole else f"{100 * part / whole:.1f} %"


def bar(frame, label, value, title, alt, key):
    """Horizontal bars, largest first."""
    with st.container(border=True):
        st.markdown(f"**{title}**")
        if frame.empty:
            st.caption("Nothing in this period.")
            return
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "grid": {"containLabel": True, "left": 8, "right": 24, "top": 8, "bottom": 8},
                "dataset": {"source": frame[[label, value]]},
                "xAxis": {"type": "value"},
                "yAxis": {"type": "category", "inverse": True},
                "series": [{"type": "bar", "encode": {"x": value, "y": label}, "label": {"show": True, "position": "right"}}],
            },
            height=70 + 26 * len(frame),
            key=key,
            alt=alt,
        )


def top_alt(frame, label, value, what):
    if frame.empty:
        return f"{what}: none in this period"
    first = frame.iloc[0]
    return f"{what}: {first[label]} first with {first[value]}"


def empty_check(frame, what):
    if frame.empty:
        st.info(f"No {what} in this period. Change the period in the sidebar.", icon=":material/info:")
        st.stop()


# ------------------------------------------------------------------------------------------------------- pages
def overview():
    requests = read("requests")
    empty_check(requests, "request")
    total = len(requests)
    latency = requests["latency_ms"]
    modes = requests["guardrails_mode"].dropna()
    latest_mode = requests.sort_values("created_at")["guardrails_mode"].dropna()
    with st.container(horizontal=True):
        st.metric("Requests", f"{total:,}", border=True)
        st.metric("Error rate", share(requests["failed"].sum(), total), border=True,
                  help="Requests that ended in an internal failure (exception or a model not ready).")
        st.metric("Latency p50", ms(data.percentile(latency, 0.5)), border=True)
        st.metric("Latency p95", ms(data.percentile(latency, 0.95)), border=True)
        st.metric("Guardrails mode", latest_mode.iloc[-1] if len(latest_mode) else "–", border=True,
                  help="Mode of the latest request: yassir = the guardrails package, fallback = minimal checks "
                       "for development only.")
    with st.container(horizontal=True):
        st.metric("Refused", share(requests["refused"].sum(), total), border=True)
        st.metric("Clarification asked", share(requests["needs_clarification"].sum(), total), border=True)
        st.metric("Requests in fallback mode", f"{int(modes.eq('fallback').sum()):,}", border=True)

    with st.container(border=True):
        st.markdown("**Requests and p95 latency over time**")
        span = requests["created_at"].max() - requests["created_at"].min()
        bucket = "1min" if span <= pd.Timedelta(hours=2) else "1h" if span <= pd.Timedelta(days=3) else "1D"
        series = (requests.set_index("created_at").resample(bucket)
                  .agg(requests=("route", "size"), p95_s=("latency_ms", lambda v: v.quantile(0.95) / 1000 if len(v) else None))
                  .reset_index())
        series = series[series["requests"] > 0]
        st.echarts_chart(
            {
                "legend": {},
                "tooltip": {"trigger": "axis"},
                "dataset": {"source": series},
                "xAxis": {"type": "time"},
                "yAxis": [{"type": "value", "name": "requests"}, {"type": "value", "name": "p95 (s)"}],
                "dataZoom": [{"type": "inside"}, {"type": "slider"}],
                "series": [
                    {"type": "bar", "name": "Requests", "encode": {"x": "created_at", "y": "requests"}},
                    {"type": "line", "name": "p95 latency (s)", "yAxisIndex": 1, "showSymbol": False,
                     "encode": {"x": "created_at", "y": "p95_s"}},
                ],
            },
            height=320,
            key="overview_time",
            alt=f"Requests per {bucket} with their p95 latency, {total} requests in this period",
        )
    by_role = data.counts(requests["role"], "requests")
    left, right = st.columns(2)
    with left:
        bar(by_role, "value", "requests", "Requests by role", top_alt(by_role, "value", "requests", "Requests by role"),
            "overview_roles")
    with right:
        mix = data.counts(modes, "requests")
        bar(mix, "value", "requests", "Guardrails mode", top_alt(mix, "value", "requests", "Guardrails mode"), "overview_modes")


def pipeline():
    requests = read("requests")
    empty_check(requests, "request")
    stages = data.stage_table(requests)
    calls = data.llm_calls(requests)
    answered = requests[requests["route"].isin(["sql", "doc", "hybrid"])]
    with st.container(horizontal=True):
        st.metric("LLM calls per question", f"{calls.mean():.2f}" if len(calls) else "–", border=True,
                  help="Router, follow-up rewrite, translation of English questions, each SQL attempt and each "
                       "document attempt.")
        st.metric("LLM calls, answered questions", f"{data.llm_calls(answered).mean():.2f}" if len(answered) else "–",
                  border=True, help="Only the questions routed to the database, the documents or both.")
        st.metric("Prompt tokens per question", f"{requests['prompt_tokens'].dropna().mean():.0f}"
                  if requests["prompt_tokens"].notna().any() else "–", border=True)
        st.metric("SQL attempts per database question",
                  f"{requests.loc[requests['sql_attempts'] > 0, 'sql_attempts'].mean():.2f}"
                  if (requests["sql_attempts"] > 0).any() else "–", border=True)

    shown = stages.dropna(subset=["p95_ms"])
    with st.container(border=True):
        st.markdown("**Latency per stage**")
        st.caption("Each stage over the requests that reached it. The answer stages (SQL, documents) only run for "
                   "questions routed there.")
        if shown.empty:
            st.caption("Nothing in this period.")
        else:
            chart = shown.assign(p50_s=shown["p50_ms"] / 1000, p95_s=shown["p95_ms"] / 1000)[["stage", "p50_s", "p95_s"]]
            slowest = shown.sort_values("p95_ms", ascending=False).iloc[0]
            st.echarts_chart(
                {
                    "legend": {},
                    "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                    "grid": {"containLabel": True, "left": 8, "right": 24, "top": 32, "bottom": 8},
                    "dataset": {"source": chart},
                    "xAxis": {"type": "value", "name": "s"},
                    "yAxis": {"type": "category", "inverse": True},
                    "series": [{"type": "bar", "name": "p50", "encode": {"x": "p50_s", "y": "stage"}},
                               {"type": "bar", "name": "p95", "encode": {"x": "p95_s", "y": "stage"}}],
                },
                height=90 + 34 * len(chart),
                key="pipeline_stages",
                alt=f"Latency per pipeline stage, slowest at p95: {slowest['stage']} ({ms(slowest['p95_ms'])})",
            )
        st.dataframe(stages, hide_index=True, width="stretch", alt="Latency per pipeline stage, p50, p95 and mean",
                     column_config={"stage": "Stage", "requests": st.column_config.NumberColumn("Requests"),
                                    "p50_ms": st.column_config.NumberColumn("p50", format="%.0f ms"),
                                    "p95_ms": st.column_config.NumberColumn("p95", format="%.0f ms"),
                                    "mean_ms": st.column_config.NumberColumn("Mean", format="%.0f ms")})
    left, right = st.columns(2)
    with left:
        distribution = calls.value_counts().sort_index().rename_axis("calls").reset_index(name="questions")
        distribution["calls"] = distribution["calls"].astype(str) + " call(s)"
        bar(distribution, "calls", "questions", "LLM calls per question",
            f"LLM calls per question, mean {calls.mean():.2f}" if len(calls) else "No question", "pipeline_calls")
    with right:
        status = data.counts(requests["sql_status"], "questions")
        bar(status, "value", "questions", "Database answers by outcome",
            top_alt(status, "value", "questions", "Database answers by outcome"), "pipeline_sql_status")


def routes():
    requests = read("requests")
    empty_check(requests, "request")
    total = len(requests)
    clarify = requests[requests["route"].eq("clarify")]
    with st.container(horizontal=True):
        st.metric("Clarifications asked", f"{len(clarify):,}", border=True)
        st.metric("Follow-ups", f"{int(requests['follow_up'].fillna(False).sum()):,}", border=True,
                  help="Questions read as the continuation of an earlier one.")
        st.metric("Follow-ups rewritten by the model", f"{int(requests['rewritten_by'].eq('model').sum()):,}", border=True)
        st.metric("Routed by the model", share(requests["route_by"].eq("model").sum(), total), border=True,
                  help="The rest is routed by rules, or stopped earlier by the input guard.")
    left, right = st.columns(2)
    with left:
        mix = data.counts(requests["route"], "requests")
        bar(mix, "value", "requests", "Route mix", top_alt(mix, "value", "requests", "Route mix"), "routes_mix")
    with right:
        reasons = data.counts(clarify["route_reason"], "questions")
        bar(reasons, "value", "questions", "Why a clarification was asked",
            top_alt(reasons, "value", "questions", "Clarification reasons"), "routes_clarify")
    with st.container(border=True):
        st.markdown("**Recent question frames**")
        st.caption("Questions are passed through the output guard (scan_output), masked again and cut to "
                   f"{data.QUESTION_CHARS} characters. There is no single confidence number: the route is decided "
                   "by rules, by the model or by the input guard, and document answers carry the score of the "
                   "best passage.")
        st.dataframe(data.frames(requests), hide_index=True, width="stretch", alt="How the latest questions were understood",
                     column_config={"time": st.column_config.DatetimeColumn("Time", format="DD/MM HH:mm:ss"),
                                    "role": "Role", "question": st.column_config.TextColumn("Question", width="large"),
                                    "intent": "Intent (route)", "subject": "Subject (tables)", "period": "Period",
                                    "missing": "Missing piece", "decided_by": "Decided by",
                                    "passage_score": st.column_config.NumberColumn("Best passage score", format="%.2f")})


def security():
    events = read("guard_events")
    requests = read("requests")
    empty_check(requests, "request")
    entry = events[events["stage"].isin(["input", "rewritten input"])]
    sql = events[events["stage"].eq("sql")]
    output = events[events["stage"].isin(["output", "output sources"])]
    refused_input = entry[entry["action"].eq("refuse")]
    access = sql[sql["sql_outcome"].eq("refused by the access check")]
    rls = sql[sql["sql_outcome"].eq("refused by the database (RLS)")]
    unsafe = output[output["output_safe"].eq(False)]
    with st.container(horizontal=True):
        st.metric("Input refusals", f"{len(refused_input):,}", border=True)
        st.metric("Neutralized inputs", f"{int(entry['neutralized'].fillna(False).sum()):,}", border=True,
                  help="Allowed, after markup or external links were taken out.")
        st.metric("SQL refused by the access check", f"{len(access):,}", border=True)
        st.metric("SQL refused by the database (RLS)", f"{len(rls):,}", border=True)
        st.metric("k-anonymity refusals", f"{int(requests['small_group'].sum()):,}", border=True,
                  help="Statistics withheld because the group has fewer than 5 people.")
        st.metric("Output guard findings", f"{len(unsafe):,}", border=True)
    left, right = st.columns(2)
    with left:
        categories = data.counts(refused_input["category"], "refusals")
        bar(categories, "value", "refusals", "Input guard refusals by category",
            top_alt(categories, "value", "refusals", "Input refusals"), "security_input")
        outcomes = data.counts(sql["sql_outcome"], "checks")
        bar(outcomes, "value", "checks", "SQL checks by outcome", top_alt(outcomes, "value", "checks", "SQL checks"),
            "security_sql")
    with right:
        rejected = sql[sql["sql_outcome"].isin(["rejected by the SQL validator", "refused by the access check"])]
        reasons = data.counts(rejected["sql_reason"].fillna(rejected["sql_category"]), "queries")
        bar(reasons, "value", "queries", "Rejected or refused SQL by reason",
            top_alt(reasons, "value", "queries", "SQL reasons"), "security_sql_reasons")
        findings = data.counts(unsafe["findings"].str.split(", ").explode(), "answers")
        bar(findings, "value", "answers", "Output guard findings by type",
            top_alt(findings, "value", "answers", "Output findings"), "security_output")
    clarified = data.counts(entry.loc[entry["action"].eq("clarify"), "category"], "questions")
    bar(clarified, "value", "questions", "Input guard: clarification asked, by category",
        top_alt(clarified, "value", "questions", "Input clarifications"), "security_clarify")


def documents():
    requests = read("requests")
    cited = read("cited_sources")
    docs = requests[requests["rag_status"].notna()]
    empty_check(docs, "document answer")
    abstained = docs["rag_status"].isin(["not_found", "unchecked"])
    corrective = docs[docs["corrective_tried"].fillna(False)]
    with st.container(horizontal=True):
        st.metric("Document answers", f"{len(docs):,}", border=True)
        st.metric("Abstentions", f"{int(abstained.sum()):,} ({share(abstained.sum(), len(docs))})", border=True,
                  help="\"I cannot find this in the documents\": no passage good enough, or no answer passed the checks.")
        st.metric("CRAG-lite retries", f"{len(corrective):,}", border=True,
                  help="One more search with glossary expansions before abstaining.")
        st.metric("Abstentions avoided", f"{int(corrective['rag_status'].eq('ok').sum()):,}", border=True,
                  help="Retries that ended with an answer.")
        st.metric("Band rows chosen by code", f"{int(docs['band_used'].sum()):,}", border=True)
    left, right = st.columns(2)
    with left:
        top = data.counts(cited["source_id"], "citations").head(10)
        bar(top, "value", "citations", "Top cited sources", top_alt(top, "value", "citations", "Top cited source"),
            "rag_sources")
    with right:
        status = data.counts(docs["rag_status"], "answers")
        bar(status, "value", "answers", "Document answers by outcome", top_alt(status, "value", "answers", "Outcomes"),
            "rag_status")
    with st.container(border=True):
        st.markdown("**Old and future versions**")
        st.caption("Archived documents are searched only when the question asks about an old version; documents "
                   "with an effective date after the reference date are reported as not in force yet.")
        with st.container(horizontal=True):
            st.metric("Cited archived", f"{int(cited['doc_status'].eq('archived').sum()):,}", border=True)
            st.metric("Cited, not in force yet", f"{int(cited['not_in_force'].sum()):,}", border=True)
            st.metric("Answers with an archived passage retrieved", f"{int(docs['archived_retrieved'].sum()):,}", border=True)
            st.metric("Answers with a not-in-force passage retrieved", f"{int(docs['not_in_force_retrieved'].sum()):,}",
                      border=True)
    retries = corrective.assign(outcome=corrective["corrective_skipped"].fillna(
        corrective["corrective_new_passages"].gt(0).map({True: "new passages found", False: "no new passage"})))
    outcome = data.counts(retries["outcome"] + " → " + retries["rag_status"], "retries")
    bar(outcome, "value", "retries", "CRAG-lite retries: what happened",
        top_alt(outcome, "value", "retries", "CRAG-lite retries"), "rag_crag")


def learning():
    feedback = read("feedback")
    terms = read("learned_terms")
    preferences = read("preferences")
    decided = feedback["decision"].fillna("rating only")
    with st.container(horizontal=True):
        st.metric("Feedback received", f"{len(feedback):,}", border=True)
        st.metric("Corrections accepted", f"{int(decided.eq('accepted').sum()):,}", border=True)
        st.metric("Corrections rejected", f"{int(decided.eq('rejected').sum()):,}", border=True)
        st.metric("Learned terms", f"{len(terms):,}", border=True)
        st.metric("Stored preferences", f"{int(preferences['people'].sum()) if len(preferences) else 0:,}", border=True,
                  help="Settings stored, all periods (one person may have several).")
    left, right = st.columns(2)
    with left:
        decisions = data.counts(decided, "feedback")
        bar(decisions, "value", "feedback", "Feedback by decision", top_alt(decisions, "value", "feedback", "Decisions"),
            "learn_decisions")
    with right:
        reasons = data.counts(feedback.loc[decided.isin(["rejected", "ignored"]), "reason"], "corrections")
        bar(reasons, "value", "corrections", "Why corrections were rejected or ignored",
            top_alt(reasons, "value", "corrections", "Rejection reasons"), "learn_reasons")
    left, right = st.columns(2)
    with left, st.container(border=True):
        st.markdown("**Learned terms**")
        st.dataframe(terms.sort_values("created_at", ascending=False) if len(terms) else terms, hide_index=True,
                     width="stretch", alt="Terms learned from corrections, with their scope",
                     column_config={"created_at": st.column_config.DatetimeColumn("Learned", format="DD/MM HH:mm"),
                                    "kind": "Kind", "term": "Term", "scope": "Scope", "status": "Status",
                                    "author_role": "Author role"})
    with right, st.container(border=True):
        st.markdown("**Preferences**")
        st.dataframe(preferences, hide_index=True, width="stretch", alt="How many people chose each preference",
                     column_config={"setting": "Setting", "value": "Value", "people": st.column_config.NumberColumn("People")})
