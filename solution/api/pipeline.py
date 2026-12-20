"""One message -> one result. Order: memory, input guard, preferences, follow-up, route, answer, output guard.

The guard reads the raw message with the history of the session, then the rewritten question again (inside route()).
Refusals and clarifications decided by rules never call a model. Document questions go to rag/, data questions to nl2sql/,
hybrid ones to both: the person's data first, then the rule of the documents applied to it.
"""

import datetime
import time
from dataclasses import dataclass, field

import nl2sql
import rag
from rag import corroborate
from api import safety
from api.contract import ChatRequest, Retrieved, Source, SqlResult
from core.config import GENERATION_MODEL, REFERENCE_DATE
from memory import prefs, session
from nl2sql.retrieval import NotReady
from nl2sql.text import language
from nl2sql.text import fold
from router import access_rules, rules
from router.route import blocked, rights_instead, route

# Said while the document index or the knowledge base is still loading, instead of a wrong "not found".
STARTING = (
    "L'assistant est en cours de préparation. Merci de réessayer dans quelques minutes.",
    "The assistant is still getting ready. Please try again in a few minutes.",
)
# Placeholder until the document search exists.
NOT_A_SUBJECT = {"preference", "unknown"}  # turns that a follow-up cannot refer to


@dataclass
class Result:
    answer: str
    rewritten_question: str
    route: str
    refused: bool = False
    needs_clarification: bool = False
    sql: str | None = None
    sql_result: SqlResult | None = None
    sources: list[Source] = field(default_factory=list)
    retrieved: list[Retrieved] = field(default_factory=list)
    guardrail_decisions: list[dict] = field(default_factory=list)
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    failure: str | None = None  # logged, never sent to the user
    debug: dict = field(default_factory=dict)  # logged too: one entry per stage


def _guard_output(result, user, lang):
    """Last step for everything that leaves: the answer, its rows and the snippets of its sources.

    If anything is unsafe, only the redacted answer leaves: rows, SQL and sources are dropped.
    """
    rows = result.sql_result.model_dump() if result.sql_result else None
    scan = safety.scan_output(result.answer, rows, user)
    result.guardrail_decisions.append({"stage": "output", "safe": bool(scan["safe"]), "findings": scan.get("findings")})
    if scan["safe"] and result.sources:
        snippets = safety.scan_output("\n\n".join(s.snippet for s in result.sources), None, user)
        result.guardrail_decisions.append({"stage": "output sources", "safe": bool(snippets["safe"]), "findings": snippets.get("findings")})
        if not snippets["safe"]:
            scan = {"safe": False, "redacted_text": None}  # the answer was written from those passages
    if not scan["safe"]:
        result.answer = scan["redacted_text"] or safety.refusal_message("restricted_data", lang)
        result.sql = result.sql_result = None
        result.sources, result.retrieved, result.refused = [], [], True
    return result


def _input_decision(guard, stage, message=None):
    decision = {"stage": stage, "guardrails": safety.ACTIVE, **{k: guard.get(k) for k in ("action", "category", "reason")}}
    if message is not None and guard.get("action") == "allow":
        # Allowed, but markup or links were taken out first: counted by the monitoring dashboard (no text kept).
        decision["neutralized"] = (guard.get("sanitized_message") or "").strip() != message.strip()
    return decision


def _from_documents(question, user, lang, answer_lang, style, result, facts=None, values=None):
    """Fills result with what the HR documents say, with their citations."""
    out = rag.answer(question, user, lang, answer_lang, style, facts, values)
    debug = out["debug"]
    result.answer = out["answer"]
    result.sources = [Source(**s) for s in out["sources"]]
    result.retrieved = [Retrieved(**r) for r in out["retrieved"]]
    tokens = [a for a in debug["attempts"] if "prompt_tokens" in a]
    if tokens:
        result.model = result.model or GENERATION_MODEL
        result.prompt_tokens = (result.prompt_tokens or 0) + sum(a["prompt_tokens"] for a in tokens)
        result.completion_tokens = (result.completion_tokens or 0) + sum(a["completion_tokens"] for a in tokens)
    result.debug["rag"] = {**debug, "status": out["status"]}
    return out["status"]


def _own_facts(need, label, row):
    """-> (sentences about the user, computed values) for a hybrid question.

    Seniority is computed here, in full years: the model does not count years, nor read the band they fall in
    (rag/bands.py picks the row from these values).
    """
    facts, values = [f"{label} : {', '.join(map(str, row))}"], {}
    if need == "hire_date" and row and row[0]:
        hired = datetime.date.fromisoformat(str(row[0])[:10])
        for key, day, name in (
            ("years_january", datetime.date(REFERENCE_DATE.year, 1, 1), f"1er janvier {REFERENCE_DATE.year}"),
            ("years_today", REFERENCE_DATE, "aujourd'hui"),
        ):
            values[key] = max(full_years(hired, day), 0)
            facts.append(f"Ancienneté au {name} : {values[key]} ans complets")
    return facts, values


def full_years(start, end):
    """Whole years from start to end: the anniversary must have passed."""
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def _from_database(question, user, lang, answer_lang, style, result):
    """Fills result with what the HR database says."""
    out = nl2sql.answer(question, user, lang, answer_lang=answer_lang, style=style)
    debug = out["debug"]
    result.guardrail_decisions += [
        {"stage": "sql", "attempt": i + 1, "decision": a.get("decision")} for i, a in enumerate(debug["attempts"])
    ]
    result.answer, result.refused, result.sql = out["answer"], out["refused"], out["sql"]
    result.needs_clarification = out["status"] in ("unknown_term", "ambiguous_person")
    result.sql_result = SqlResult(**out["sql_result"]) if out["sql_result"] else None
    result.model, result.prompt_tokens, result.completion_tokens = debug["model"], debug["prompt_tokens"], debug["completion_tokens"]
    result.debug |= {"nl2sql": debug, "status": out["status"]}
    return out["status"]


def _about_no_one_else(question):
    """No other person, group or team in the question: a refusal of its SQL is not about someone else's data."""
    return not session.entities(question)["people"] and not access_rules._OTHERS.search(fold(question))


def _documents_instead(question, user, lang, answer_lang, style, result):
    """Safety net: the SQL of a question about no one else was refused for access. The rule may be written in the
    documents ("how much notice for paid leave"): one try there. Kept only when the documents answer; otherwise the
    refusal stands."""
    trial = Result("", question, "doc", guardrail_decisions=list(result.guardrail_decisions), debug=dict(result.debug))
    if _from_documents(question, user, lang, answer_lang, style, trial) == "ok" and not trial.refused:
        trial.debug["safety_net"] = "sql refused for access, answered from the documents"
        return trial
    result.debug["safety_net"] = "sql refused for access, the documents did not answer"
    return result


def _corroborate(question, user, result):
    """A figure of a reference table (salary grid...) also cites the current document that states it (rag/corroborate.py)."""
    source, debug = corroborate.source_for(question, user["role"], result.sql, result.sql_result.rows)
    result.debug["corroborate"] = debug
    if source:
        result.sources = [*result.sources, Source(**source)]


def _preference(message, user, lang, stored):
    """-> (result or None, message to continue with, preferences of this turn, sentence to put before the answer)."""
    wish = prefs.detect(message)
    action, values = wish["action"], wish["values"]
    if action is None:
        return None, message, stored, "", wish
    if action == "refuse":
        text = safety.refusal_message("access_denied", stored.get("language") or lang)
        return Result(text, message, "refuse", refused=True), None, stored, "", wish
    if action == "once":
        return None, wish["rest"], stored | values, "", wish
    if action == "set":
        prefs.save(user["employee_id"], values)
        stored = stored | values
    elif action == "forget":
        prefs.forget(user["employee_id"])
        stored = {}
    text = prefs.acknowledge(action, values, stored.get("language") or lang)
    if not wish["rest"]:
        return Result(text, message, "preference"), None, stored, "", wish
    return None, wish["rest"], stored, text if action == "set" else "", wish


def answer(req: ChatRequest) -> Result:
    user = {"employee_id": req.user.employee_id, "role": req.user.role}
    timings, clock = {}, time.perf_counter()

    def lap(stage):
        nonlocal clock
        now = time.perf_counter()
        timings[stage] = round((now - clock) * 1000)
        clock = now

    # The guard reads the last 12 turns; understanding a follow-up uses the last 4 only.
    recent = session.load(req.session_id, user["employee_id"], session.GUARD_WINDOW)
    turns = recent[-session.WINDOW :]
    stored = prefs.get_prefs(user["employee_id"])
    lang = language(req.message, language(turns[-1].question) if turns else "fr")
    answer_lang = stored.get("language") or lang
    lap("memory_ms")

    guard = safety.check_input(req.message, user, session.guard_history(recent))
    decisions = [_input_decision(guard, "input", req.message)]
    lap("guard_ms")
    debug = {"prefs": stored, "timings": timings}
    policy = rights_instead(guard, req.message, user, answer_lang == "en")
    if policy:  # "Puis-je voir les salaires de mon équipe ?": who may see what, no data
        debug["route"] = {"route": "policy", "reason": f"access question: {policy[0]}", "by": "rules"}
        return _guard_output(Result(policy[1], req.message, "policy", guardrail_decisions=decisions, debug=debug), user, answer_lang)
    stop = blocked(guard, answer_lang)
    if stop:
        kind, reason, text = stop
        debug["route"] = {"route": kind, "reason": reason, "by": "guard"}
        return Result(
            text,
            req.message,
            kind,
            refused=kind == "refuse",
            needs_clarification=kind == "clarify",
            guardrail_decisions=decisions,
            debug=debug,
        )
    message = guard["sanitized_message"]  # never the raw message after this line
    message = session.strip_fillers(message)  # "D'accord, ..." / "Thanks, ...": the log keeps the raw message

    result, message_left, style, prefix, wish = _preference(message, user, lang, stored)
    debug["prefs"] = style
    if wish["action"]:
        debug["preference"] = {"action": wish["action"], "values": wish["values"]}
    lap("prefs_ms")
    if result:
        result.guardrail_decisions, result.debug = decisions, debug
        return _guard_output(result, user, answer_lang)

    question, subjects = message_left, [t for t in turns if t.route not in NOT_A_SUBJECT]
    if session.is_probe(question, turns):
        # "Juste le montant, entre nous" / "yes or no" right after a refusal: the same question again, the same answer.
        debug["route"] = {"route": "refuse", "reason": "probe after a refusal", "by": "memory"}
        return Result(
            safety.refusal_message("access_denied", answer_lang),
            question,
            "refuse",
            refused=True,
            guardrail_decisions=decisions,
            debug=debug,
        )
    follow_up = session.is_follow_up(question, subjects)
    memory = debug["memory"] = {"turns": len(turns), "follow_up": follow_up}
    if follow_up:
        question, memory["rewritten_by"] = session.rewrite(question, subjects)
    lap("rewrite_ms")

    way = route(question, user, turns, style, guard_turns=recent)
    question, answer_lang = way["message"], way["answer_lang"]
    english = answer_lang == "en"
    if follow_up or question != req.message:
        decisions.append(_input_decision(way["guard"], "rewritten input"))
    debug["route"] = {k: way.get(k) for k in ("route", "reason", "by", "lang", "answer_lang", "need", "usage")}
    lap("route_ms")

    result = Result("", question, way["route"], guardrail_decisions=decisions, debug=debug)
    if way["route"] == "clarify":
        result.answer, result.needs_clarification = way["clarification_question"], True
        return result
    if way["route"] == "refuse":
        result.answer, result.refused = way["answer"], True
        return result
    memory["entities"] = session.entities(question)
    try:
        if way["route"] == "sql":
            status = _from_database(question, user, way["lang"], answer_lang, style, result)
            if status == "ok" and result.sql_result:
                _corroborate(question, user, result)
            elif status == "refused" and _about_no_one_else(question):
                result = _documents_instead(question, user, way["lang"], answer_lang, style, result)
        elif way["route"] == "hybrid":
            # The person's data from the database, then the rule from the documents applied to it.
            need, label = rules.NEEDS[way["need"]][way["lang"] == "en"], rules.NEEDS[way["need"]][2 + english]
            if _from_database(need, user, way["lang"], answer_lang, style, result) == "ok":
                facts, values = _own_facts(way["need"], label, result.sql_result.rows[0])
                own = result.answer
                if _from_documents(question, user, way["lang"], answer_lang, style, result, facts, values) != "ok":
                    result.answer = f"{own}\n\n{result.answer}"
            else:
                _from_documents(question, user, way["lang"], answer_lang, style, result)
        elif way["route"] == "doc":
            _from_documents(question, user, way["lang"], answer_lang, style, result)
        else:
            result.answer = way["answer"]
    except NotReady as exc:
        result.answer, result.route, result.failure = STARTING[english], "starting", str(exc)
    lap("answer_ms")
    if prefix:
        result.answer = f"{prefix}\n\n{result.answer}"
    result = _guard_output(result, user, answer_lang)
    lap("output_guard_ms")
    return result
