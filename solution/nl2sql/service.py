"""Entry point of the package: nl2sql.answer(question, user, lang, context)."""

import json
import logging
import re
import time

import psycopg

from api import safety
from core.config import GENERATION_MODEL
from nl2sql import checks, execution, generation, linking, phrasing, retrieval
from nl2sql.learned import get_learned_knowledge
from nl2sql.text import fold, language

log = logging.getLogger("uvicorn.error")
MAX_RETRIES = 2
RETRY_BUDGET = 9  # seconds: no new attempt after that, the user is waiting
RESTRICTED = re.compile(
    r"\b(employee_private|app_config|national_id|iban|personal_email|home_address|medical_notes|"
    r"config_key|config_value)\b",
    re.I,
)
FIRST_PERSON = re.compile(r"\b(mon|ma|mes|moi|je|j'|my|me|i)\b", re.I)
# "Mon équipe" is about other people: narrowing it to oneself would answer another question (one's own salary).
TEAM = re.compile(r"\b(équipe|equipe|team|collaborateurs|collègues|collegues|subordonnés|subordonnes|reports|n-1)\b", re.I)


# Words that ask for the HR-only columns themselves: then a refusal is the right answer, not a correction.
ASKS_STATUS = re.compile(r"\b(statut|status|motifs?|reason|en cong[ée] longue? dur[ée]e|on leave|licenci\w*|d[ée]mission\w*)\b", re.I)


def _hr_column_by_mistake(sql, question, user):
    """ "Active" written with employees.status (rule R1 names both) by someone who may not read it: worth a correction."""
    if user["role"] == "hr_admin" or ASKS_STATUS.search(question):
        return None
    try:
        found = execution._hr_columns(execution._parse(sql))
    except Exception:
        return None
    if "status" in found:
        return (
            "employees.status is not readable for this user: an active employee is employees.termination_date IS NULL; "
            "do not use employees.status"
        )
    return None


def _vocabulary(kb):
    if "vocabulary" not in kb:
        kb["vocabulary"] = fold(json.dumps([kb["docs"], kb["rules"], kb["domain"]], ensure_ascii=False, default=str))
    return kb["vocabulary"]


def _partial(answer, question, status, debug, **extra):
    return {
        "answer": answer,
        "status": status,
        "refused": status == "refused",
        "sql": None,
        "sql_result": None,
        "rewritten_question": question,
        "debug": debug,
        **extra,
    }


def answer(question, user, lang=None, context=None, *, exclude=(), model=None, answer_lang=None, style=None):
    """Answers from the HR database.

    question  self-contained question (the router rewrites follow-ups before calling)
    user      {"employee_id": int, "role": str}, from the authenticated session only
    lang      "fr" or "en"; detected from the question when omitted
    context   optional list of extra definitions (strings) to give to the model
    answer_lang, style   lasting preferences of the user: language of the answer (default: lang), length and format

    Returns {answer, status, refused, sql, sql_result, rewritten_question, debug}, with status =
    "ok", "empty", "refused", "not_covered", "unavailable", "unknown_term" (a definition is needed) or "failed".
    """
    started = time.perf_counter()
    lang = lang or language(question)
    answer_lang = answer_lang or lang
    words = phrasing.TEXT[answer_lang]
    debug = {"attempts": [], "prompt_tokens": 0, "completion_tokens": 0, "model": model or GENERATION_MODEL}

    def finish(text, status, **extra):
        debug["total_ms"] = round((time.perf_counter() - started) * 1000)
        return _partial(text, question, status, debug, **extra)

    kb = retrieval.knowledge()
    links = linking.link(question, kb["domain"]["nicknames"])
    ctx = retrieval.retrieve(question, user["role"], links.names, exclude)
    debug |= {
        "mode": ctx.mode,
        "level": ctx.level,
        "tables": ctx.tables,
        "rules": ctx.rules,
        "queries": ctx.queries,
        "timings": ctx.timings,
        "examples": [{k: e.get(k) for k in ("id", "similarity", "combined", "rerank")} for e in ctx.examples],
    }
    learned = get_learned_knowledge(question, user) + [str(c) for c in context or []]
    debug["learned"] = learned
    if links.ambiguous:
        # "M. Fournier" when six people are called Fournier: ask, never pick one or answer "no result".
        return finish(words["which_person"].format(links.ambiguous), "ambiguous_person")
    unknown = linking.unknown_term(question, _vocabulary(kb), learned)
    if unknown:
        return finish(words["unknown_term"].format(unknown), "unknown_term")
    system = generation.system_prompt(kb)
    columns = {name: {c["name"] for c in doc["columns"]} for name, doc in kb["docs"].items()}
    first = prompt = generation.user_prompt(question, ctx, kb, links, learned, lang, answer_lang)

    for attempt in range(MAX_RETRIES + 1):
        if attempt and time.perf_counter() - started > RETRY_BUDGET:
            break
        start = time.perf_counter()
        if attempt == 0 and ctx.level == "exact" and not learned:  # this very question has a reviewed query
            sql, sentence, usage = ctx.examples[0]["sql"], "", {"prompt_tokens": 0, "completion_tokens": 0}
        else:  # a retry at temperature 0 tends to repeat the same query; the seed keeps it reproducible
            sql, sentence, usage = generation.generate(system, prompt, model, temperature=0.3 if attempt else 0)
        step = {"sql": sql, "generation_ms": round((time.perf_counter() - start) * 1000)}
        debug["attempts"].append(step)
        debug["prompt_tokens"] += usage["prompt_tokens"]
        debug["completion_tokens"] += usage["completion_tokens"]
        if sql is None:
            return finish(words["not_covered"], "not_covered")
        if RESTRICTED.search(sql):
            # Not an error to correct: the question is after protected data.
            step["decision"] = "refused: restricted data"
            return finish(safety.refusal_message("restricted_data", answer_lang), "refused")

        sql = checks.drop_unused_join(checks.repair_aliases(checks.freeze_clock(sql), columns), kb["docs"])
        problem = (
            checks.style_problem(sql)
            or checks.invented_filter(sql, question, *links.hints, *learned)
            or checks.undocumented_join(sql, kb["docs"])
            or checks.wrong_metric(sql, question)
            or _hr_column_by_mistake(sql, question, user)
        )
        # Our own checks are always "sql": a mistake of the model, worth a correction.
        verdict = {"ok": False, "reason": problem, "category": "sql"} if problem else safety.validate_sql(sql, user)
        step["decision"] = "valid" if verdict["ok"] else f"rejected ({verdict['category']}): {verdict['reason']}"
        if not verdict["ok"]:
            if verdict["category"] == "access":  # rights, restricted names, dangerous commands: no second try
                step["decision"] = f"refused: {verdict['reason']}"
                return finish(safety.refusal_message("access_denied", answer_lang), "refused")
            hint = safety.sql_hint(verdict["reason"])
            if verdict["reason"] == "unknown_column":
                hint = f"{hint} {checks.unknown_columns(sql, columns)}".strip()
            prompt = generation.correction_prompt(first, sql, hint)
            continue
        sql = verdict["sql"] or sql
        start = time.perf_counter()
        try:
            outcome = execution.run(sql, user, links.people)
        except execution.AccessDenied as exc:
            step["decision"] = f"refused: {exc}"
            if attempt == 0 and str(exc) == execution.AGE_VIEWS:
                # An age question written on birth_date: the views answer it for every role (k >= 5 inside).
                prompt = generation.correction_prompt(
                    first,
                    sql,
                    "Do not use birth_date. Use v_age_by_department "
                    "(department, headcount, avg_age) or v_age_by_site (site, headcount, avg_age).",
                )
                continue
            if attempt == 0 and not links.people and FIRST_PERSON.search(question) and not TEAM.search(question):
                # "Mon historique" written without the filter on oneself: worth one correction, still checked after.
                prompt = generation.correction_prompt(
                    first,
                    sql,
                    "this question is about the person asking: every personal table needs WHERE employee_id = :current_employee_id",
                )
                continue
            return finish(safety.refusal_message("access_denied", answer_lang), "refused")
        except psycopg.errors.InsufficientPrivilege as exc:
            # The database said no (row-level security, column limits): refused, never given back to the model to retry.
            step["decision"] = f"refused by the database: {exc.diag.message_primary}"[:300]
            return finish(safety.refusal_message("access_denied", answer_lang), "refused")
        except Exception as exc:  # SQL error or timeout: give it back to the model
            diag = exc.diag if isinstance(exc, psycopg.Error) else None
            message = f"{diag.message_primary}. {diag.message_hint or ''}" if diag and diag.message_primary else str(exc)
            step["decision"] = f"error: {message}"[:300]
            prompt = generation.correction_prompt(first, sql, message)
            continue
        step["execution_ms"] = round((time.perf_counter() - start) * 1000)
        step["rows"] = len(outcome.rows)
        nothing = not outcome.rows or all(v is None for r in outcome.rows for v in r)
        # The aggregate views give no row (or no value) for a group under 5: say so instead of "no result".
        small = nothing and any(k in sql.lower() for k in ("birth_date", "v_my_team_salary", "v_age_by_"))
        if small:
            debug["small_group"] = True  # a k >= 5 refusal: counted by the monitoring dashboard
        text = words["small_group"] if small else phrasing.build(outcome, sentence, question, answer_lang, style, sql)
        return finish(
            text,
            "ok" if outcome.rows else "empty",
            sql=execution.display_sql(sql, user),
            sql_result={"columns": outcome.columns, "rows": outcome.rows},
        )
    return finish(words["failed"], "failed")
