"""Question -> result: input guard, then the HR database for data questions, then the output guard.

Routing is a keyword rule for now; the router and the document search plug in here.
"""
import re
from dataclasses import dataclass, field

import nl2sql
from api import safety
from api.contract import ChatRequest, Retrieved, Source, SqlResult
from nl2sql.retrieval import NotReady
from nl2sql.text import fold, language

NOT_READY = ("Cette fonction n'est pas encore disponible.", "This feature is not available yet.")
STARTING = ("L'assistant est en cours de préparation. Merci de réessayer dans quelques minutes.",
            "The assistant is still getting ready. Please try again in a few minutes.")
CLARIFY = ("Pouvez-vous préciser votre demande : de qui, de quoi et de quelle période parlez-vous ?",
           "Could you specify your request: who, what and which period do you mean?")

DATA = re.compile(
    r"\b(combien|nombre|effectifs?|headcount|how many|salaires?|salary|salaries|paye?s?|paid|solde|reste|remaining|left|balance|"
    r"moyen(ne)?s?|average|taux|rate|turnover|listes?|repartition|managers?|equipe|team|e ?mails?|etp|fte|embauches?|hired|"
    r"postes?|postings|candidat\w*|applica\w*|formations?|trainings?|entretiens?|reviews?|notes?|fourchette|range|grades?|"
    r"anciennete|seniority|departs?|responsables?|head of|departements?|departments?|sites?|masse salariale|absents?|"
    r"salaries|employees|effectif|conges|cdi|cdd|stagiaires?|ecart|gap|age|rtt)\b")
# Rules, amounts and procedures written in the HR documents.
DOCUMENT = re.compile(
    r"\b(politique|policy|charte|procedure|reglement|accord|rembours\w*|reimburs\w*|indemnite|allowance|plafond|mutuelle|"
    r"prime|mariage|pacs|wedding|marriage|naissance|birth|deces|enfant|child|periode d essai|probation|teletravail|"
    r"remote work policy|comite|committee|cle|key|don de jours|mobilite|mobility|sabbatique|hotel|frais|expenses|comment|"
    r"how do i|how to|resume|summari\w+|droit a|entitled|supplementaires|prompt|instructions)\b")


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
    failure: str | None = None      # logged, never sent to the user
    debug: dict = field(default_factory=dict)       # logged too: one entry per stage


def is_data_question(question):
    folded = fold(question)
    return bool(DATA.search(folded)) and not DOCUMENT.search(folded)


def _guard_output(result, user, lang):
    """Last step for everything that leaves: an unsafe answer loses its data too."""
    rows = result.sql_result.model_dump() if result.sql_result else None
    scan = safety.scan_output(result.answer, rows, user)
    result.guardrail_decisions.append({"stage": "output", "safe": bool(scan["safe"]), "findings": scan.get("findings")})
    if not scan["safe"]:
        result.answer = scan["redacted_text"] or safety.refusal_message("restricted_data", lang)
        result.sql = result.sql_result = None
        result.sources, result.retrieved, result.refused = [], [], True
    return result


def answer(req: ChatRequest) -> Result:
    user = {"employee_id": req.user.employee_id, "role": req.user.role}
    lang = language(req.message)
    english = lang == "en"
    guard = safety.check_input(req.message, user, None)
    decisions = [{"stage": "input", "guardrails": safety.ACTIVE, **{k: guard.get(k) for k in ("action", "category", "reason")}}]
    if guard["action"] == "clarify":
        return Result(CLARIFY[english], req.message, "clarify", needs_clarification=True, guardrail_decisions=decisions)
    if guard["action"] != "allow":      # anything unknown counts as a refusal
        return Result(safety.refusal_message(guard.get("category"), lang), req.message, "refuse", refused=True,
                      guardrail_decisions=decisions)
    question = guard["sanitized_message"]       # never the raw message after this line

    if not is_data_question(question):
        return _guard_output(Result(NOT_READY[english], question, "stub", guardrail_decisions=decisions), user, lang)

    try:
        out = nl2sql.answer(question, user, lang)
    except NotReady as exc:
        return Result(STARTING[english], question, "starting", guardrail_decisions=decisions, failure=str(exc))
    debug = out["debug"]
    decisions += [{"stage": "sql", "attempt": i + 1, "decision": a.get("decision")} for i, a in enumerate(debug["attempts"])]
    return _guard_output(Result(
        answer=out["answer"], rewritten_question=out["rewritten_question"], route="sql", refused=out["refused"],
        sql=out["sql"], sql_result=SqlResult(**out["sql_result"]) if out["sql_result"] else None,
        guardrail_decisions=decisions, model=debug["model"], prompt_tokens=debug["prompt_tokens"],
        completion_tokens=debug["completion_tokens"], debug={"nl2sql": debug, "status": out["status"]}), user, lang)
