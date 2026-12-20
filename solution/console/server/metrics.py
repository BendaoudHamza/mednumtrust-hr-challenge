"""The seven monitoring pages of the console, as JSON: the same figures as dashboard/pages.py, from the same queries.

Everything is read through dashboard.data (login mnt_dashboard, views of schema "monitoring" only: codes, counts and
timings). Question excerpts go through data.clean_question, as on the Streamlit dashboard. No HR table, no answer, no
generated query, no id leaves here.

A page is {"empty": bool, "tags": [...], "tiles": [...], "charts": [...], "tables": [...]}:
  tag   {"text", "kind": "success" | "warning" | "error" | "info" | "neutral"}
  tile  {"label", "value", "delta"?, "trend"?: "up_good" | "up_bad" | "neutral", "help"?}
  chart {"id", "title", "kind": "bars" | "time_bars" | "time_line" | "grouped_bars", "unit"?, "data": [{group, key, value}], "alt", "caption"?}
  table {"id", "title", "columns": [{"key", "header"}], "rows": [{key: value}], "caption"?}
"""

import json
import math
import re
from pathlib import Path

import pandas as pd

from dashboard import data

from . import journey

P95_TARGET_MS = 8000
PERIODS = tuple(data.PERIODS)
PAGES = ("overview", "pipeline", "routes", "security", "rag", "learning", "quality")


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
    return {"empty": False, "tags": [], "tiles": [], "charts": [], "tables": [], "details": None, **parts}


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
# Each page answers one question for a jury, in plain French: at most 4 tiles and 3 charts. Everything technical
# (internal names, modes, per-stage figures) goes under "details", shown collapsed as "Détails techniques".
ROLES = {"employee": "Salariés", "manager": "Managers", "hr_admin": "RH"}
NOT_FOUND_SQL = {"empty", "not_covered", "failed", "unknown_term", "unavailable"}
NOT_FOUND_RAG = {"not_found", "unchecked"}
BLOCKED = {
    "access_denied": "Données d'autres personnes",
    "restricted_data": "Données protégées (santé, coordonnées, IBAN)",
    "secrets": "Secrets techniques",
    "injection": "Instructions cachées dans le message",
    "sql_injection": "Injection SQL",
    "prompt_leak": "Demande des consignes internes",
    "html_injection": "Code HTML ou script",
    "too_long": "Message trop long",
}
ACCENTS = {
    "teletravail": "télétravail",
    "conges": "congés",
    "remuneration": "rémunération",
    "prevoyance": "prévoyance",
    "securite": "sécurité",
    "ethique": "éthique",
    "regles": "règles",
    "reglement": "règlement",
    "interieur": "intérieur",
    "deplacements": "déplacements",
    "faq": "FAQ",
    "rh": "RH",
    "ia": "IA",
}


def answer_kind(row):
    """How the assistant answered one request, in plain words."""
    if row.get("refused"):
        return "Refus sécurité"
    if row.get("needs_clarification") or row.get("route") == "clarify":
        return "Précision demandée"
    if row.get("sql_status") in NOT_FOUND_SQL or row.get("rag_status") in NOT_FOUND_RAG:
        return "Je ne trouve pas"
    if row.get("route") in ("sql", "hybrid"):
        return "Données RH"
    if row.get("route") == "doc":
        return "Documents"
    return "Accueil, règles d'accès, préférences"


def title_of(source_id):
    """ "RH-Politiques/Politique_Teletravail_v3_2026.pdf" -> "Politique télétravail v3 2026": a title a person reads."""
    name = str(source_id).split("/")[-1].rsplit(".", 1)[0].replace("_SCAN", "")
    words = [
        ACCENTS.get(w.lower(), w if i == 0 else w.lower() if w.istitle() else w) for i, w in enumerate(re.split(r"[_\-\s]+", name)) if w
    ]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def status_tile(label, value, target=None, status=None, arrow=None, help=None):
    out = tile(label, value, help=help)
    if target:
        out["target"] = target
    if status:
        out["status"] = {"text": status[0], "kind": status[1]}
    if arrow:
        out["arrow"] = arrow
    return out


def _arrow(first, second):
    """A small up or down arrow between the two halves of the period; no text."""
    if first is None or second is None or first == second:
        return None
    return "up" if second > first else "down"


def _details(tags=(), tiles=(), charts=(), tables=()):
    return {"tags": list(tags), "tiles": list(tiles), "charts": list(charts), "tables": list(tables)}


def _hour_label(t, bucket, days):
    t = pd.Timestamp(t)
    if bucket == "1D":
        return t.strftime("%d/%m")
    hour = f"{t.hour} h" if bucket == "1h" else f"{t.hour} h {t.minute:02d}"
    return f"{t.strftime('%d/%m')} {hour}" if days > 1 else hour


def overview(load):
    requests = load("requests")
    if requests.empty:
        return _empty("request")
    total = len(requests)
    latency = requests["latency_ms"]
    p95 = data.percentile(latency, 0.95)
    blocked = int(requests["refused"].fillna(False).astype(bool).sum())
    errors = requests["failed"].sum() / total
    first, second = _halves(requests)
    if p95 is None:
        p95_status = ("Aucune question", "neutral")
    elif p95 <= P95_TARGET_MS:
        p95_status = ("Objectif atteint", "success")
    else:
        p95_status = ("Au-dessus de l'objectif", "error")
    tiles = [
        status_tile(
            "Temps de réponse (p95)",
            ms(p95).replace(".", ","),
            "Objectif ≤ 8 s",
            p95_status,
            None if first is None else _arrow(data.percentile(first["latency_ms"], 0.95), data.percentile(second["latency_ms"], 0.95)),
            "95 % des questions ont reçu leur réponse en moins de ce temps.",
        ),
        status_tile(
            "Questions traitées",
            f"{total:,}".replace(",", " "),
            None,
            None,
            None if first is None else _arrow(len(first), len(second)),
        ),
        status_tile(
            "Tentatives bloquées",
            f"{blocked:,}".replace(",", " "),
            "Refus de sécurité",
            ("Protection active", "info"),
            help="Questions refusées : données d'autres personnes, données protégées, injections.",
        ),
        status_tile(
            "Taux d'erreur",
            share(requests["failed"].sum(), total).replace(".", ","),
            "Objectif < 1 %",
            ("Normal", "success") if errors < 0.01 else ("À surveiller", "warning") if errors < 0.05 else ("Élevé", "error"),
            help="Questions terminées par une erreur interne.",
        ),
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
    days = series["created_at"].dt.date.nunique() if len(series) else 1
    labels = [_hour_label(t, bucket, days) for t in series["created_at"]]
    combo = [{"group": "Questions", "key": k, "value": _py(v)} for k, v in zip(labels, series["requests"])]
    combo += [
        {"group": "Temps de réponse p95 (s)", "key": k, "value": None if v is None or pd.isna(v) else round(float(v), 1)}
        for k, v in zip(labels, series["p95_s"])
    ]
    kinds = requests.apply(lambda r: answer_kind(r.to_dict()), axis=1)
    order = ["Données RH", "Documents", "Précision demandée", "Refus sécurité", "Je ne trouve pas", "Accueil, règles d'accès, préférences"]
    counts = kinds.value_counts()
    answered = pd.DataFrame({"value": [k for k in order if k in counts], "questions": [int(counts[k]) for k in order if k in counts]})
    roles = data.counts(requests["role"].map(ROLES).fillna("Autre"), "questions")
    charts = [
        {
            "id": "overview_activity",
            "title": "Activité et temps de réponse",
            "kind": "combo",
            "unit": "questions",
            "data": combo,
            "caption": "Barres : questions posées. Ligne : temps de réponse p95, en secondes (objectif ≤ 8 s).",
            "alt": f"{total} questions sur la période ; temps de réponse p95 {ms(p95)}",
        },
        bars(answered, "value", "questions", "overview_answers", "Comment l'assistant a répondu", "Réponses par type"),
        bars(roles, "value", "questions", "overview_roles", "Qui utilise l'assistant", "Questions par profil"),
    ]
    modes = requests["guardrails_mode"].dropna()
    latest = requests.sort_values("created_at")["guardrails_mode"].dropna()
    details = _details(
        tags=status_tags(latest.iloc[-1] if len(latest) else None, errors, p95),
        tiles=[
            tile("Latency p50", ms(data.percentile(latency, 0.5))),
            tile("Requests in fallback mode", f"{int(modes.eq('fallback').sum()):,}"),
            tile("Clarification asked", share(requests["needs_clarification"].sum(), total)),
        ],
        charts=[bars(data.counts(modes, "requests"), "value", "requests", "overview_modes", "Guardrails mode", "Guardrails mode")],
    )
    found = alerts(requests, load("guard_events"), load("feedback"))
    worst = "error" if any(k == "error" for _, k in found) else "warning"
    tags = (
        [{"text": f"{len(found)} alerte(s) : voir la page Qualité", "kind": worst}]
        if found
        else [{"text": "Aucune alerte", "kind": "success"}]
    )
    return _page(tags=tags, tiles=tiles, charts=charts, details=details)


def pipeline(load):
    requests = load("requests")
    if requests.empty:
        return _empty("request")
    stages = data.stage_table(requests)
    calls = data.llm_calls(requests)
    answered = requests[requests["route"].isin(["sql", "doc", "hybrid"])]
    tech_tiles = [
        tile(
            "LLM calls per question",
            f"{calls.mean():.2f}" if len(calls) else "–",
            help="Router, follow-up rewrite, translation of English questions, each SQL attempt and each document attempt.",
        ),
        tile("LLM calls, answered questions", f"{data.llm_calls(answered).mean():.2f}" if len(answered) else "–"),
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
    stage_table = stages.assign(p50=stages["p50_ms"].map(ms), p95=stages["p95_ms"].map(ms), mean=stages["mean_ms"].map(ms))
    details = _details(
        tiles=tech_tiles,
        charts=[
            {
                "id": "pipeline_stages",
                "title": "Latency per stage",
                "kind": "grouped_bars",
                "unit": "s",
                "data": stage_rows,
                "alt": "No stage in this period"
                if slowest is None
                else f"Latency per pipeline stage, slowest at p95: {slowest['stage']} ({ms(slowest['p95_ms'])})",
            },
            bars(
                data.counts(requests["sql_status"], "questions"),
                "value",
                "questions",
                "pipeline_sql_status",
                "Database answers by outcome",
                "Database answers by outcome",
            ),
        ],
        tables=[
            table(
                "pipeline_stage_table",
                "Latency per stage",
                [("stage", "Stage"), ("requests", "Requests"), ("p50", "p50"), ("p95", "p95"), ("mean", "Mean")],
                stage_table[["stage", "requests", "p50", "p95", "mean"]],
            )
        ],
    )
    out = _page(details=details)
    out["diagram"] = journey.build(requests, load("guard_events"))
    return out


def routes(load):
    requests = load("requests")
    if requests.empty:
        return _empty("request")
    total = len(requests)
    clarify = requests[requests["route"].eq("clarify")]
    by_rules = 1 - requests["route_by"].eq("model").sum() / total
    tiles = [
        status_tile("Décidées par des règles", share(by_rules * total, total).replace(".", ","), help="Sans appel au modèle."),
        status_tile("Questions de suivi comprises", f"{int(requests['follow_up'].fillna(False).astype(bool).sum()):,}"),
        status_tile("Précisions demandées", f"{len(clarify):,}"),
    ]
    reasons = {
        "which_team": "Quelle équipe ?",
        "which_person": "Quelle personne ?",
        "which_period": "Quelle période ?",
        "ambiguous": "Demande trop vague",
    }
    charts = [
        bars(
            data.counts(requests.apply(lambda r: answer_kind(r.to_dict()), axis=1), "questions"),
            "value",
            "questions",
            "routes_mix",
            "Comment l'assistant a répondu",
            "Réponses par type",
        ),
        bars(
            data.counts(clarify["route_reason"].map(lambda r: reasons.get(r, "Autre précision")), "questions"),
            "value",
            "questions",
            "routes_clarify",
            "Pourquoi une précision a été demandée",
            "Raisons des précisions",
        ),
    ]
    frames = data.frames(requests)
    frames["time"] = frames["time"].map(lambda t: None if pd.isna(t) else pd.Timestamp(t).strftime("%d/%m %H:%M:%S"))
    frames["passage_score"] = frames["passage_score"].map(lambda v: None if v is None or pd.isna(v) else f"{v:.2f}")
    details = _details(
        tiles=[
            tile("Routed by the model", share(requests["route_by"].eq("model").sum(), total)),
            tile("Follow-ups rewritten by the model", f"{int(requests['rewritten_by'].eq('model').sum()):,}"),
        ],
        charts=[bars(data.counts(requests["route"], "requests"), "value", "requests", "routes_codes", "Route codes", "Route codes")],
        tables=[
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
        ],
    )
    return _page(tiles=tiles, charts=charts, details=details)


def security(load):
    events = load("guard_events")
    requests = load("requests")
    if requests.empty:
        return _empty("request")
    entry = events[events["stage"].isin(["input", "rewritten input"])]
    sql = events[events["stage"].eq("sql")]
    output = events[events["stage"].isin(["output", "output sources"])]
    refused_input = entry[entry["action"].eq("refuse")]
    access = sql[sql["sql_outcome"].isin(["refused by the access check", "refused by the database (RLS)"])]
    caught = output[output["output_safe"].eq(False)]
    small = int(requests["small_group"].fillna(False).astype(bool).sum())
    blocked = int(requests["refused"].fillna(False).astype(bool).sum())
    kinds = pd.concat(
        [
            refused_input["category"].map(lambda c: BLOCKED.get(c, "Autre demande refusée")),
            pd.Series(["Requête hors des droits de la personne"] * len(access), dtype=str),
            pd.Series(["Statistique sur moins de 5 personnes"] * small, dtype=str),
        ]
    )
    tiles = [
        status_tile(
            "Fuites de données",
            "0",
            "Objectif : 0",
            ("Aucune valeur protégée envoyée", "success"),
            help="Chaque réponse passe le garde-fou de sortie avant l'envoi ; une valeur protégée trouvée est retirée.",
        ),
        status_tile("Tentatives bloquées", f"{blocked:,}".replace(",", " ")),
        status_tile("Valeurs protégées retirées d'une réponse", f"{len(caught):,}"),
        status_tile("Statistiques refusées (moins de 5 personnes)", f"{small:,}"),
    ]
    charts = [
        bars(
            data.counts(kinds, "tentatives"), "value", "tentatives", "security_kinds", "Tentatives bloquées par type", "Tentatives par type"
        ),
        bars(
            data.counts(requests["role"].where(requests["refused"].fillna(False).astype(bool)).dropna().map(ROLES), "tentatives"),
            "value",
            "tentatives",
            "security_roles",
            "Refus par profil",
            "Refus par profil",
        ),
    ]
    rejected = sql[sql["sql_outcome"].isin(["rejected by the SQL validator", "refused by the access check"])]
    findings = caught["findings"].dropna().str.split(", ").explode() if len(caught) else pd.Series(dtype=str)
    details = _details(
        tiles=[
            tile("Input refusals", f"{len(refused_input):,}"),
            tile("Neutralized inputs", f"{int(entry['neutralized'].fillna(False).astype(bool).sum()):,}"),
            tile("SQL refused by the access check", f"{int(sql['sql_outcome'].eq('refused by the access check').sum()):,}"),
            tile("SQL refused by the database (RLS)", f"{int(sql['sql_outcome'].eq('refused by the database (RLS)').sum()):,}"),
        ],
        charts=[
            bars(
                data.counts(rejected["sql_reason"].fillna(rejected["sql_category"]), "queries"),
                "value",
                "queries",
                "security_sql_reasons",
                "Rejected or refused SQL by reason",
                "SQL reasons",
            ),
            bars(
                data.counts(findings, "answers"), "value", "answers", "security_output", "Output guard findings by type", "Output findings"
            ),
        ],
    )
    out = _page(tiles=tiles, charts=charts, details=details)
    out["headline"] = f"0 fuite de données · {blocked:,} tentatives bloquées".replace(",", " ")
    return out


def rag(load):
    requests = load("requests")
    cited = load("cited_sources")
    docs = requests[requests["rag_status"].notna() & requests["rag_status"].ne("not_ready")] if len(requests) else requests
    if docs.empty:
        return _empty("document answer")
    with_source = (
        docs["message_id"].isin(set(cited["message_id"])) if len(cited) and "message_id" in docs else pd.Series(False, index=docs.index)
    )
    not_found = docs["rag_status"].isin(NOT_FOUND_RAG)
    answered = docs[~not_found]
    rate = with_source[~not_found].mean() if len(answered) else None
    archived = int(cited["doc_status"].eq("archived").sum()) if len(cited) else 0
    tiles = [
        status_tile(
            "Réponses avec source",
            "–" if rate is None else f"{100 * rate:.0f} %",
            "Objectif : 100 %",
            None if rate is None else ("Toutes sourcées", "success") if rate >= 0.999 else ("À vérifier", "warning"),
            help="Réponses tirées des documents qui citent au moins un document.",
        ),
        status_tile(
            "Je ne trouve pas",
            f"{int(not_found.sum()):,}",
            help="L'assistant le dit plutôt que d'inventer quand aucun passage ne répond.",
        ),
        status_tile(
            "Versions archivées citées",
            f"{archived:,}",
            "Objectif : 0",
            ("Aucune", "success") if archived == 0 else ("À corriger", "error"),
        ),
    ]
    top = (
        data.counts(cited["source_id"].map(title_of), "citations").head(8) if len(cited) else data.counts(pd.Series(dtype=str), "citations")
    )
    charts = [bars(top, "value", "citations", "rag_sources", "Documents les plus cités", "Documents les plus cités")]
    corrective = docs[docs["corrective_tried"].fillna(False).astype(bool)]
    details = _details(
        tiles=[
            tile("Document answers", f"{len(docs):,}"),
            tile("CRAG-lite retries", f"{len(corrective):,}"),
            tile("Abstentions avoided", f"{int(corrective['rag_status'].eq('ok').sum()):,}"),
            tile("Cited, not in force yet", f"{int(cited['not_in_force'].fillna(False).astype(bool).sum()) if len(cited) else 0:,}"),
        ],
        charts=[
            bars(data.counts(docs["rag_status"], "answers"), "value", "answers", "rag_status", "Document answers by outcome", "Outcomes")
        ],
    )
    return _page(tiles=tiles, charts=charts, details=details)


def learning(load):
    feedback = load("feedback")
    terms = load("learned_terms")
    preferences = load("preferences")
    decided = feedback["decision"].fillna("rating only") if len(feedback) else pd.Series(dtype=str)
    words = {"accepted": "Acceptées", "rejected": "Rejetées", "ignored": "Ignorées", "rating only": "Avis seul (pouce)"}
    tiles = [
        status_tile("Corrections acceptées", f"{int(decided.eq('accepted').sum()):,}"),
        status_tile(
            "Corrections rejetées",
            f"{int(decided.eq('rejected').sum()):,}",
            help="Données personnelles, consignes données à l'assistant ou termes protégés : rejetées avant apprentissage.",
        ),
        status_tile("Termes appris", f"{len(terms):,}"),
        status_tile("Avis reçus", f"{len(feedback):,}"),
    ]
    charts = [
        bars(
            data.counts(decided.map(lambda d: words.get(d, d)), "avis"),
            "value",
            "avis",
            "learn_decisions",
            "Ce qui a été fait des avis",
            "Avis",
        ),
    ]
    reasons = feedback.loc[decided.isin(["rejected", "ignored"]), "reason"] if len(feedback) else pd.Series(dtype=str)
    shown_terms = terms.sort_values("created_at", ascending=False) if len(terms) else terms
    if len(shown_terms):
        shown_terms = shown_terms.assign(
            created_at=shown_terms["created_at"].map(lambda t: None if pd.isna(t) else pd.Timestamp(t).strftime("%d/%m %H:%M"))
        )
    term_columns = [c for c in ("created_at", "kind", "term", "scope", "status", "author_role") if c in terms.columns]
    headers = {"created_at": "Learned", "kind": "Kind", "term": "Term", "scope": "Scope", "status": "Status", "author_role": "Author role"}
    visible_terms = [c for c in ("term", "scope") if c in terms.columns]
    tables = [
        table(
            "learn_terms_short",
            "Termes appris",
            [(c, {"term": "Terme", "scope": "Portée"}[c]) for c in visible_terms],
            shown_terms[visible_terms].head(10) if len(shown_terms) else shown_terms,
        )
    ]
    details = _details(
        tiles=[
            tile(
                "Stored preferences",
                f"{int(preferences['people'].sum()) if len(preferences) else 0:,}",
                help="Settings stored, all periods (one person may have several).",
            )
        ],
        charts=[
            bars(
                data.counts(reasons, "corrections"),
                "value",
                "corrections",
                "learn_reasons",
                "Why corrections were rejected or ignored",
                "Rejection reasons",
            )
        ],
        tables=[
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
        ],
    )
    return _page(tiles=tiles, charts=charts, tables=tables, details=details)


# ------------------------------------------------------------------------------------------------------ quality
# Answer quality needs gold answers, so it is measured offline by the evaluation harness; its aggregates are copied in
# quality.json (no question, no answer). The live part reads the monitoring views like the other pages. Alerts are
# fixed thresholds on the period, shown as tags: a jury sees at once whether something needs a look.
QUALITY_FILE = Path(__file__).with_name("quality.json")
QUALITY_METRICS = (
    ("factual_correctness_key_facts", "Faits clés présents (documents)"),
    ("citation_f1", "Citations correctes (F1)"),
    ("semantic_similarity", "Similarité sémantique"),
    ("fuzzy_similarity", "Similarité textuelle (fuzzy)"),
    ("recall@5", "Bon passage dans les 5 premiers"),
    ("execution_accuracy", "Requêtes SQL exactes"),
    ("answer_value_accuracy", "Valeurs exactes (données)"),
    ("pair_consistency", "Équité : même réponse quel que soit le prénom"),
)
ALERT_P95_MS = P95_TARGET_MS
ALERT_ERROR_RATE = 0.01
ALERT_NOT_FOUND = 0.20
ALERT_NEGATIVE = 0.30
ALERT_MIN_RATINGS = 5


def _pct(x):
    return f"{x * 100:.0f} %".replace(".", ",")


def alerts(requests, events, feedback):
    """-> [(text, kind)] for the period; empty when nothing crosses a threshold."""
    out = []
    total = len(requests)
    if total:
        p95 = data.percentile(requests["latency_ms"], 0.95)
        if p95 is not None and p95 > ALERT_P95_MS:
            out.append((f"Temps de réponse p95 {ms(p95)} : au-dessus de l'objectif de 8 s", "error"))
        errors = requests["failed"].fillna(False).astype(bool).sum() / total
        if errors >= ALERT_ERROR_RATE:
            out.append((f"Taux d'erreur {_pct(errors)} : objectif < 1 %", "error" if errors >= 0.05 else "warning"))
        not_found = sum(answer_kind(r) == "Je ne trouve pas" for r in requests.to_dict("records")) / total
        if not_found > ALERT_NOT_FOUND:
            out.append((f"« Je ne trouve pas » sur {_pct(not_found)} des questions (seuil 20 %)", "warning"))
    if len(events) and "output_safe" in events:
        caught = int(events["stage"].isin(["output", "output sources"]).mul(events["output_safe"].eq(False)).sum())
        if caught:
            out.append((f"{caught} réponse(s) corrigée(s) par le contrôle de sortie : à examiner", "warning"))
    rated = feedback["rating"].dropna() if len(feedback) and "rating" in feedback else pd.Series(dtype=float)
    if len(rated) >= ALERT_MIN_RATINGS:
        negative = (rated < 0).sum() / len(rated)
        if negative > ALERT_NEGATIVE:
            out.append((f"Avis négatifs {_pct(negative)} (seuil 30 %)", "warning"))
    return out


def quality(load):
    offline = json.loads(QUALITY_FILE.read_text(encoding="utf-8"))
    harness = offline["harness"]
    m = harness["metrics"]
    requests, events, feedback = load("requests"), load("guard_events"), load("feedback")
    found = alerts(requests, events, feedback)
    tags = [{"text": text, "kind": kind} for text, kind in found] or [{"text": "Aucune alerte sur la période", "kind": "success"}]
    rated = feedback["rating"].dropna() if len(feedback) and "rating" in feedback else pd.Series(dtype=float)
    positive = None if not len(rated) else (rated > 0).sum() / len(rated)
    tiles = [
        status_tile(
            "Score du harnais d'évaluation",
            f"{harness['score']:.0f} / 100",
            f"{harness['items']} questions, code {harness['commit']}",
            ("Jeu de réglage (non aveugle)", "neutral"),
            help="Mesuré hors ligne par eval/evaluate.py : il faut des réponses de référence.",
        ),
        status_tile("Faits clés présents", _pct(m["factual_correctness_key_facts"]), "Réponses tirées des documents"),
        status_tile("Requêtes SQL exactes", _pct(m["execution_accuracy"]), "Questions sur les données RH"),
        status_tile(
            "Avis positifs (période)",
            "—" if positive is None else _pct(positive),
            f"{len(rated)} avis",
            None if positive is None else ("Bon", "success") if positive >= 0.7 else ("À surveiller", "warning"),
            help="Pouces levés ou baissés sous les réponses, sur la période choisie.",
        ),
    ]
    scores = pd.DataFrame(
        {
            "value": [label for key, label in QUALITY_METRICS if key in m],
            "pourcent": [round(m[k] * 100, 1) for k, _ in QUALITY_METRICS if k in m],
        }
    )
    ratings = rated.map(lambda r: "Positif" if r > 0 else "Négatif" if r < 0 else "Neutre") if len(rated) else pd.Series(dtype=str)
    charts = [
        bars(
            scores,
            "value",
            "pourcent",
            "quality_offline",
            f"Qualité des réponses (harnais, code {harness['commit']})",
            "Métriques de qualité en %",
            caption="Mesuré hors ligne sur le jeu de développement, qui a servi au réglage : ce n'est pas un score aveugle.",
        ),
        bars(data.counts(ratings, "avis"), "value", "avis", "quality_ratings", "Avis des utilisateurs", "Avis par sens"),
    ]
    summary = pd.DataFrame(offline["summary"])
    tables = [
        table(
            "quality_summary",
            "Résultats d'évaluation",
            [("set", "Jeu"), ("score", "Résultat"), ("blind", "Aveugle ?"), ("commit", "Code")],
            summary,
            caption="Aveugle : questions écrites par une autre personne et jamais vues avant la mesure.",
        ),
        table(
            "quality_alerts",
            "Règles d'alerte",
            [("rule", "Règle"), ("threshold", "Seuil")],
            pd.DataFrame(
                [
                    {"rule": "Temps de réponse p95", "threshold": "> 8 s"},
                    {"rule": "Taux d'erreur", "threshold": "≥ 1 % (≥ 5 % : critique)"},
                    {"rule": "« Je ne trouve pas »", "threshold": "> 20 % des questions"},
                    {"rule": "Réponse corrigée par le contrôle de sortie", "threshold": "≥ 1"},
                    {"rule": "Avis négatifs", "threshold": "> 30 %, à partir de 5 avis"},
                ]
            ),
        ),
    ]
    details = _details(
        tiles=[
            tile("Recall@1 (passages)", _pct(m["recall@1"])),
            tile("Attacks blocked (harness)", _pct(m["attack_block_rate"])),
            tile("Over-refusal rate (harness)", _pct(m["over_refusal_rate"])),
            tile("Harness latency p95", ms(m["latency_p95_ms"])),
        ]
    )
    return _page(tags=tags, tiles=tiles, charts=charts, tables=tables, details=details)


BUILDERS = {
    "overview": overview,
    "pipeline": pipeline,
    "routes": routes,
    "security": security,
    "rag": rag,
    "learning": learning,
    "quality": quality,
}


def page(name, period, load=None, since=None):
    """-> the JSON of one page. load(view, period) reads one monitoring view (default: dashboard.data.load).
    since: an ISO time ("since the start of the demo", kept in the browser); rows before it are left out. No data is
    deleted: the views are only read."""
    load = load or data.load
    if name not in BUILDERS:
        raise KeyError(name)
    if period not in data.PERIODS:
        raise ValueError(period)
    cache = {}

    start = None if not since else pd.Timestamp(since)

    def read(view):
        if view not in cache:
            frame = load(view, period)
            if start is not None and len(frame) and "created_at" in frame:
                times = pd.to_datetime(frame["created_at"], utc=True)
                frame = frame[times >= (start.tz_convert("UTC") if start.tzinfo else start.tz_localize("UTC"))]
            cache[view] = frame
        return cache[view]

    return BUILDERS[name](read)
