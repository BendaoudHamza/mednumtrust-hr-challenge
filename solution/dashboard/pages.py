"""The six pages of the monitoring dashboard. Each reads the monitoring views through dashboard.data only."""

import re
import zlib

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
    except Exception as exc:  # never show the exception text: it may hold a host or a login name
        st.error(f"Cannot read the monitoring view {name} ({type(exc).__name__}). Is the database up?", icon=":material/error:")
        st.stop()


def ms(value):
    return "–" if value is None or pd.isna(value) else f"{value / 1000:.1f} s" if value >= 1000 else f"{value:.0f} ms"


def share(part, whole):
    return "–" if not whole else f"{100 * part / whole:.1f} %"


# Carbon data visualization, categorical palette (light), in Carbon's order (also theme.chartCategoricalColors).
PALETTE = [
    "#6929c4",
    "#1192e8",
    "#005d5d",
    "#9f1853",
    "#fa4d56",
    "#570408",
    "#198038",
    "#002d9c",
    "#ee538b",
    "#b28600",
    "#009d9a",
    "#012749",
    "#8a3800",
    "#a56eff",
]
# One series, one color, on every page: the color comes from the series or category name, never from its position in
# a chart. The names seen most get Carbon's order; any other name gets a fixed color from its checksum.
COLORS = {
    name: PALETTE[i]
    for i, name in enumerate(
        [
            "Requests",
            "p50",
            "p95",
            "sql",
            "doc",
            "hybrid",
            "clarify",
            "refuse",
            "policy",
            "yassir",
            "fallback",
            "employee",
            "manager",
            "hr_admin",
        ]
    )
}
AXIS = {"axisLabel": {"fontSize": 12, "color": "#525252"}, "nameTextStyle": {"fontSize": 12, "color": "#525252"}}
P95_TARGET_MS = 8000


def color(name):
    name = str(name)
    return COLORS.get(name) or PALETTE[zlib.crc32(name.encode("utf-8")) % len(PALETTE)]


def kpi(label, value, *, delta=None, delta_color="normal", help=None, description=None):
    """A Carbon tile: label, big value and, when given, a delta (dashboard/app.py styles .st-key-kpi_*)."""
    with st.container(key="kpi_" + re.sub(r"\W+", "_", label.lower()).strip("_")):
        st.metric(label, value, delta=delta, delta_color=delta_color, help=help, delta_description=description)


def halves(requests):
    """The requests of the first and of the second half of the period shown, to give each tile its trend."""
    times = requests["created_at"]
    middle = times.min() + (times.max() - times.min()) / 2
    first, second = requests[times < middle], requests[times >= middle]
    return (first, second) if len(first) and len(second) else (None, None)


def bar(frame, label, value, title, alt, key):
    """Horizontal bars, largest first. Each bar has the fixed color of its category (color())."""
    with st.container(border=True, key=f"card_{key}"):
        st.markdown(f"**{title}**")
        if frame.empty:
            st.caption("Nothing in this period.")
            return
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "grid": {"containLabel": True, "left": 8, "right": 24, "top": 8, "bottom": 8},
                "xAxis": {"type": "value", **AXIS},
                "yAxis": {"type": "category", "inverse": True, "data": [str(v) for v in frame[label]], **AXIS},
                "series": [
                    {
                        "type": "bar",
                        "name": value,
                        "label": {"show": True, "position": "right"},
                        "data": [{"value": v, "itemStyle": {"color": color(k)}} for k, v in zip(frame[label], frame[value])],
                    }
                ],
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
    p95 = data.percentile(latency, 0.95)
    status_tags(latest_mode.iloc[-1] if len(latest_mode) else None, requests["failed"].sum() / total, p95)
    first, second = halves(requests)
    trend = "vs the first half of the period"

    def change(f):
        return None if first is None else f(second) - f(first)

    errors = change(lambda r: 100 * r["failed"].sum() / len(r))
    p50_change = change(lambda r: data.percentile(r["latency_ms"], 0.5) or 0)
    p95_change = change(lambda r: data.percentile(r["latency_ms"], 0.95) or 0)
    with st.container(horizontal=True):
        kpi(
            "Requests",
            f"{total:,}",
            delta=None if first is None else f"{len(second) - len(first):+,}",
            delta_color="off",
            description=trend,
        )
        kpi(
            "Error rate",
            share(requests["failed"].sum(), total),
            delta=None if errors is None else f"{errors:+.1f} pt",
            delta_color="inverse",
            description=trend,
            help="Requests that ended in an internal failure (exception or a model not ready).",
        )
        kpi(
            "Latency p50",
            ms(data.percentile(latency, 0.5)),
            delta=None if p50_change is None else f"{p50_change / 1000:+.1f} s",
            delta_color="inverse",
            description=trend,
        )
        kpi(
            "Latency p95",
            ms(p95),
            delta=None if p95_change is None else f"{p95_change / 1000:+.1f} s",
            delta_color="inverse",
            description=trend,
        )
    with st.container(horizontal=True):
        kpi("Refused", share(requests["refused"].sum(), total))
        kpi("Clarification asked", share(requests["needs_clarification"].sum(), total))
        kpi("Requests in fallback mode", f"{int(modes.eq('fallback').sum()):,}")

    with st.container(border=True, key="card_overview_time"):
        st.markdown("**Requests and p95 latency over time**")
        span = requests["created_at"].max() - requests["created_at"].min()
        bucket = "1min" if span <= pd.Timedelta(hours=2) else "1h" if span <= pd.Timedelta(days=3) else "1D"
        series = (
            requests.set_index("created_at")
            .resample(bucket)
            .agg(requests=("route", "size"), p95_s=("latency_ms", lambda v: v.quantile(0.95) / 1000 if len(v) else None))
            .reset_index()
        )
        series = series[series["requests"] > 0]
        st.echarts_chart(
            {
                "legend": {},
                "tooltip": {"trigger": "axis"},
                "dataset": {"source": series},
                "xAxis": {"type": "time", **AXIS},
                "yAxis": [{"type": "value", "name": "requests", **AXIS}, {"type": "value", "name": "p95 (s)", **AXIS}],
                "dataZoom": [{"type": "inside"}, {"type": "slider"}],
                "series": [
                    {
                        "type": "bar",
                        "name": "Requests",
                        "encode": {"x": "created_at", "y": "requests"},
                        "itemStyle": {"color": color("Requests")},
                    },
                    {
                        "type": "line",
                        "name": "p95",
                        "yAxisIndex": 1,
                        "showSymbol": False,
                        "encode": {"x": "created_at", "y": "p95_s"},
                        "itemStyle": {"color": color("p95")},
                        "lineStyle": {"color": color("p95"), "width": 2},
                    },
                ],
            },
            height=320,
            key="overview_time",
            alt=f"Requests per {bucket} with their p95 latency, {total} requests in this period",
        )
    by_role = data.counts(requests["role"], "requests")
    left, right = st.columns(2)
    with left:
        bar(by_role, "value", "requests", "Requests by role", top_alt(by_role, "value", "requests", "Requests by role"), "overview_roles")
    with right:
        mix = data.counts(modes, "requests")
        bar(mix, "value", "requests", "Guardrails mode", top_alt(mix, "value", "requests", "Guardrails mode"), "overview_modes")


def status_tags(mode, error_rate, p95):
    """Carbon status tags: guardrails mode, error rate, p95 against the 8 s target. The words carry the status too."""
    with st.container(horizontal=True, key="status_tags"):
        if mode == "yassir":
            st.badge("Guardrails: package", icon=":material/verified_user:", color="green", help="The guardrails package is active.")
        elif mode == "fallback":
            st.badge(
                "Guardrails: fallback, development only",
                icon=":material/gpp_bad:",
                color="red",
                help="Minimal checks only: never for a demonstration or production.",
            )
        else:
            st.badge("Guardrails: unknown", icon=":material/help:", color="gray")
        rate = f"{100 * error_rate:.1f} %"
        if error_rate < 0.01:
            st.badge(f"Error rate {rate}: normal", icon=":material/check_circle:", color="green")
        elif error_rate < 0.05:
            st.badge(f"Error rate {rate}: to watch", icon=":material/warning:", color="orange")
        else:
            st.badge(f"Error rate {rate}: high", icon=":material/error:", color="red")
        if p95 is None:
            st.badge("p95: no request", icon=":material/help:", color="gray")
        elif p95 <= 0.8 * P95_TARGET_MS:
            st.badge(f"p95 {ms(p95)}: within the 8 s target", icon=":material/check_circle:", color="green")
        elif p95 <= P95_TARGET_MS:
            st.badge(f"p95 {ms(p95)}: close to the 8 s target", icon=":material/warning:", color="orange")
        else:
            st.badge(f"p95 {ms(p95)}: above the 8 s target", icon=":material/error:", color="red")
        st.badge("Read-only", icon=":material/info:", color="blue", help="Login mnt_dashboard reads the monitoring views only.")


def pipeline():
    requests = read("requests")
    empty_check(requests, "request")
    stages = data.stage_table(requests)
    calls = data.llm_calls(requests)
    answered = requests[requests["route"].isin(["sql", "doc", "hybrid"])]
    with st.container(horizontal=True):
        kpi(
            "LLM calls per question",
            f"{calls.mean():.2f}" if len(calls) else "–",
            help="Router, follow-up rewrite, translation of English questions, each SQL attempt and each document attempt.",
        )
        kpi(
            "LLM calls, answered questions",
            f"{data.llm_calls(answered).mean():.2f}" if len(answered) else "–",
            help="Only the questions routed to the database, the documents or both.",
        )
        kpi(
            "Prompt tokens per question",
            f"{requests['prompt_tokens'].dropna().mean():.0f}" if requests["prompt_tokens"].notna().any() else "–",
        )
        kpi(
            "SQL attempts per database question",
            f"{requests.loc[requests['sql_attempts'] > 0, 'sql_attempts'].mean():.2f}" if (requests["sql_attempts"] > 0).any() else "–",
        )

    shown = stages.dropna(subset=["p95_ms"])
    with st.container(border=True, key="card_pipeline_stages"):
        st.markdown("**Latency per stage**")
        st.caption("Each stage over the requests that reached it. The answer stages (SQL, documents) only run for questions routed there.")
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
                    "xAxis": {"type": "value", "name": "s", **AXIS},
                    "yAxis": {"type": "category", "inverse": True, **AXIS},
                    "series": [
                        {"type": "bar", "name": "p50", "encode": {"x": "p50_s", "y": "stage"}, "itemStyle": {"color": color("p50")}},
                        {"type": "bar", "name": "p95", "encode": {"x": "p95_s", "y": "stage"}, "itemStyle": {"color": color("p95")}},
                    ],
                },
                height=90 + 34 * len(chart),
                key="pipeline_stages",
                alt=f"Latency per pipeline stage, slowest at p95: {slowest['stage']} ({ms(slowest['p95_ms'])})",
            )
        st.dataframe(
            stages,
            hide_index=True,
            width="stretch",
            alt="Latency per pipeline stage, p50, p95 and mean",
            column_config={
                "stage": "Stage",
                "requests": st.column_config.NumberColumn("Requests"),
                "p50_ms": st.column_config.NumberColumn("p50", format="%.0f ms"),
                "p95_ms": st.column_config.NumberColumn("p95", format="%.0f ms"),
                "mean_ms": st.column_config.NumberColumn("Mean", format="%.0f ms"),
            },
        )
    left, right = st.columns(2)
    with left:
        distribution = calls.value_counts().sort_index().rename_axis("calls").reset_index(name="questions")
        distribution["calls"] = distribution["calls"].astype(str) + " call(s)"
        bar(
            distribution,
            "calls",
            "questions",
            "LLM calls per question",
            f"LLM calls per question, mean {calls.mean():.2f}" if len(calls) else "No question",
            "pipeline_calls",
        )
    with right:
        status = data.counts(requests["sql_status"], "questions")
        bar(
            status,
            "value",
            "questions",
            "Database answers by outcome",
            top_alt(status, "value", "questions", "Database answers by outcome"),
            "pipeline_sql_status",
        )


def routes():
    requests = read("requests")
    empty_check(requests, "request")
    total = len(requests)
    clarify = requests[requests["route"].eq("clarify")]
    with st.container(horizontal=True):
        kpi("Clarifications asked", f"{len(clarify):,}")
        kpi(
            "Follow-ups",
            f"{int(requests['follow_up'].fillna(False).sum()):,}",
            help="Questions read as the continuation of an earlier one.",
        )
        kpi("Follow-ups rewritten by the model", f"{int(requests['rewritten_by'].eq('model').sum()):,}")
        kpi(
            "Routed by the model",
            share(requests["route_by"].eq("model").sum(), total),
            help="The rest is routed by rules, or stopped earlier by the input guard.",
        )
    left, right = st.columns(2)
    with left:
        mix = data.counts(requests["route"], "requests")
        bar(mix, "value", "requests", "Route mix", top_alt(mix, "value", "requests", "Route mix"), "routes_mix")
    with right:
        reasons = data.counts(clarify["route_reason"], "questions")
        bar(
            reasons,
            "value",
            "questions",
            "Why a clarification was asked",
            top_alt(reasons, "value", "questions", "Clarification reasons"),
            "routes_clarify",
        )
    with st.container(border=True, key="card_routes_frames"):
        st.markdown("**Recent question frames**")
        st.caption(
            "Questions are passed through the output guard (scan_output), masked again and cut to "
            f"{data.QUESTION_CHARS} characters. There is no single confidence number: the route is decided "
            "by rules, by the model or by the input guard, and document answers carry the score of the "
            "best passage."
        )
        st.dataframe(
            data.frames(requests),
            hide_index=True,
            width="stretch",
            alt="How the latest questions were understood",
            column_config={
                "time": st.column_config.DatetimeColumn("Time", format="DD/MM HH:mm:ss"),
                "role": "Role",
                "question": st.column_config.TextColumn("Question", width="large"),
                "intent": "Intent (route)",
                "subject": "Subject (tables)",
                "period": "Period",
                "missing": "Missing piece",
                "decided_by": "Decided by",
                "passage_score": st.column_config.NumberColumn("Best passage score", format="%.2f"),
            },
        )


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
        kpi("Input refusals", f"{len(refused_input):,}")
        kpi(
            "Neutralized inputs",
            f"{int(entry['neutralized'].fillna(False).sum()):,}",
            help="Allowed, after markup or external links were taken out.",
        )
        kpi("SQL refused by the access check", f"{len(access):,}")
        kpi("SQL refused by the database (RLS)", f"{len(rls):,}")
        kpi(
            "k-anonymity refusals",
            f"{int(requests['small_group'].sum()):,}",
            help="Statistics withheld because the group has fewer than 5 people.",
        )
        kpi("Output guard findings", f"{len(unsafe):,}")
    left, right = st.columns(2)
    with left:
        categories = data.counts(refused_input["category"], "refusals")
        bar(
            categories,
            "value",
            "refusals",
            "Input guard refusals by category",
            top_alt(categories, "value", "refusals", "Input refusals"),
            "security_input",
        )
        outcomes = data.counts(sql["sql_outcome"], "checks")
        bar(outcomes, "value", "checks", "SQL checks by outcome", top_alt(outcomes, "value", "checks", "SQL checks"), "security_sql")
    with right:
        rejected = sql[sql["sql_outcome"].isin(["rejected by the SQL validator", "refused by the access check"])]
        reasons = data.counts(rejected["sql_reason"].fillna(rejected["sql_category"]), "queries")
        bar(
            reasons,
            "value",
            "queries",
            "Rejected or refused SQL by reason",
            top_alt(reasons, "value", "queries", "SQL reasons"),
            "security_sql_reasons",
        )
        findings = data.counts(unsafe["findings"].str.split(", ").explode(), "answers")
        bar(
            findings,
            "value",
            "answers",
            "Output guard findings by type",
            top_alt(findings, "value", "answers", "Output findings"),
            "security_output",
        )
    clarified = data.counts(entry.loc[entry["action"].eq("clarify"), "category"], "questions")
    bar(
        clarified,
        "value",
        "questions",
        "Input guard: clarification asked, by category",
        top_alt(clarified, "value", "questions", "Input clarifications"),
        "security_clarify",
    )


def documents():
    requests = read("requests")
    cited = read("cited_sources")
    docs = requests[requests["rag_status"].notna()]
    empty_check(docs, "document answer")
    abstained = docs["rag_status"].isin(["not_found", "unchecked"])
    corrective = docs[docs["corrective_tried"].fillna(False)]
    with st.container(horizontal=True):
        kpi("Document answers", f"{len(docs):,}")
        kpi(
            "Abstentions",
            f"{int(abstained.sum()):,} ({share(abstained.sum(), len(docs))})",
            help="\"I cannot find this in the documents\": no passage good enough, or no answer passed the checks.",
        )
        kpi("CRAG-lite retries", f"{len(corrective):,}", help="One more search with glossary expansions before abstaining.")
        kpi("Abstentions avoided", f"{int(corrective['rag_status'].eq('ok').sum()):,}", help="Retries that ended with an answer.")
        kpi("Band rows chosen by code", f"{int(docs['band_used'].sum()):,}")
    left, right = st.columns(2)
    with left:
        top = data.counts(cited["source_id"], "citations").head(10)
        bar(top, "value", "citations", "Top cited sources", top_alt(top, "value", "citations", "Top cited source"), "rag_sources")
    with right:
        status = data.counts(docs["rag_status"], "answers")
        bar(status, "value", "answers", "Document answers by outcome", top_alt(status, "value", "answers", "Outcomes"), "rag_status")
    with st.container(border=True, key="card_rag_versions"):
        st.markdown("**Old and future versions**")
        st.caption(
            "Archived documents are searched only when the question asks about an old version; documents "
            "with an effective date after the reference date are reported as not in force yet."
        )
        with st.container(horizontal=True):
            kpi("Cited archived", f"{int(cited['doc_status'].eq('archived').sum()):,}")
            kpi("Cited, not in force yet", f"{int(cited['not_in_force'].sum()):,}")
            kpi("Answers with an archived passage retrieved", f"{int(docs['archived_retrieved'].sum()):,}")
            kpi("Answers with a not-in-force passage retrieved", f"{int(docs['not_in_force_retrieved'].sum()):,}")
    retries = corrective.assign(
        outcome=corrective["corrective_skipped"].fillna(
            corrective["corrective_new_passages"].gt(0).map({True: "new passages found", False: "no new passage"})
        )
    )
    outcome = data.counts(retries["outcome"] + " → " + retries["rag_status"], "retries")
    bar(
        outcome,
        "value",
        "retries",
        "CRAG-lite retries: what happened",
        top_alt(outcome, "value", "retries", "CRAG-lite retries"),
        "rag_crag",
    )


def learning():
    feedback = read("feedback")
    terms = read("learned_terms")
    preferences = read("preferences")
    decided = feedback["decision"].fillna("rating only")
    with st.container(horizontal=True):
        kpi("Feedback received", f"{len(feedback):,}")
        kpi("Corrections accepted", f"{int(decided.eq('accepted').sum()):,}")
        kpi("Corrections rejected", f"{int(decided.eq('rejected').sum()):,}")
        kpi("Learned terms", f"{len(terms):,}")
        kpi(
            "Stored preferences",
            f"{int(preferences['people'].sum()) if len(preferences) else 0:,}",
            help="Settings stored, all periods (one person may have several).",
        )
    left, right = st.columns(2)
    with left:
        decisions = data.counts(decided, "feedback")
        bar(decisions, "value", "feedback", "Feedback by decision", top_alt(decisions, "value", "feedback", "Decisions"), "learn_decisions")
    with right:
        reasons = data.counts(feedback.loc[decided.isin(["rejected", "ignored"]), "reason"], "corrections")
        bar(
            reasons,
            "value",
            "corrections",
            "Why corrections were rejected or ignored",
            top_alt(reasons, "value", "corrections", "Rejection reasons"),
            "learn_reasons",
        )
    left, right = st.columns(2)
    with left, st.container(border=True, key="card_learn_terms"):
        st.markdown("**Learned terms**")
        st.dataframe(
            terms.sort_values("created_at", ascending=False) if len(terms) else terms,
            hide_index=True,
            width="stretch",
            alt="Terms learned from corrections, with their scope",
            column_config={
                "created_at": st.column_config.DatetimeColumn("Learned", format="DD/MM HH:mm"),
                "kind": "Kind",
                "term": "Term",
                "scope": "Scope",
                "status": "Status",
                "author_role": "Author role",
            },
        )
    with right, st.container(border=True, key="card_learn_prefs"):
        st.markdown("**Preferences**")
        st.dataframe(
            preferences,
            hide_index=True,
            width="stretch",
            alt="How many people chose each preference",
            column_config={"setting": "Setting", "value": "Value", "people": st.column_config.NumberColumn("People")},
        )
