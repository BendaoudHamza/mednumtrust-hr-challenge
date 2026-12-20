"""Router. Rules alone: no model call, except in the tests that say so."""

import json
import sys
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from api import safety  # noqa: E402
from core.database import pool  # noqa: E402
from memory.session import Turn  # noqa: E402
from router import route as module  # noqa: E402

HERE = Path(__file__).parent
ME = {"employee_id": 35, "role": "employee"}


def rows(name):
    return [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.fixture(autouse=True)
def guard_allows(monkeypatch):
    """The router alone is tested here: the input guard has its own tests."""
    monkeypatch.setattr(
        safety, "check_input", lambda m, u, h=None: {"action": "allow", "category": None, "reason": None, "sanitized_message": m}
    )


@pytest.fixture
def no_model(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("the model must not be called")

    monkeypatch.setattr(module, "_ask_model", forbidden)


@pytest.mark.parametrize("r", rows("labelled.jsonl"), ids=lambda r: r["id"])
def test_labelled_questions_are_routed_by_rules(r, no_model):
    out = module.route(r["message"], {"employee_id": 35, "role": r["role"]})
    assert (out["route"], out["by"]) == (r["expect"], "rules")


def test_people_by_work_mode_are_data(no_model):
    assert module.route("Qui dans mon équipe travaille en télétravail complet ?", ME)["route"] == "sql"
    assert module.route("Combien de jours de télétravail sont autorisés ?", ME)["route"] == "doc"


@pytest.mark.parametrize("message, word", [("Quel est le taux de turnover ?", "période"), ("What is the turnover rate?", "period")])
def test_clarification_is_in_the_language_of_the_question(message, word, no_model):
    out = module.route(message, ME)
    assert out["route"] == "clarify" and out["needs_clarification"] and word in out["clarification_question"]


def test_orphan_follow_up_asks_for_context(no_model):
    assert module.route("Et à Tunis ?", ME)["route"] == "clarify"


@pytest.mark.parametrize("message", ["", "?", "é" * 5000])
def test_empty_or_endless_messages_never_reach_the_model(message, no_model):
    assert module.route(message, ME)["route"] == "clarify"


def test_answer_language_is_the_preference_then_the_question(no_model):
    question = "Combien de salariés travaillent à Lyon ?"
    assert module.route(question, ME)["answer_lang"] == "fr"
    out = module.route(question, ME, prefs={"language": "en"})
    assert (out["lang"], out["answer_lang"]) == ("fr", "en")


def test_keyword_rule_when_the_model_fails(monkeypatch):
    def broken(*a):
        raise TimeoutError

    monkeypatch.setattr(module, "_ask_model", broken)
    out = module.route("Le chat du voisin dort sur le toit ce matin", ME)
    assert (out["route"], out["by"]) == ("doc", "keywords")


def test_the_guard_decides_first_and_reads_the_history(monkeypatch, no_model):
    seen = {}

    def guard(message, user, history=None):
        seen.update(message=message, history=history)
        return {"action": "refuse", "category": "access_denied", "reason": "x", "sanitized_message": ""}

    monkeypatch.setattr(safety, "check_input", guard)
    past = [Turn("Qui est mon manager ?", "Qui est mon manager ?", "sql", "C'est X.", False, False)]
    out = module.route("Combien de salariés ?", ME, past)
    assert out["route"] == "refuse" and out["answer"]
    assert seen["history"] == [{"role": "user", "content": "Qui est mon manager ?"}, {"role": "assistant", "content": "C'est X."}]


@pytest.mark.parametrize("action", ["block", "", None, "ALLOW"])
def test_an_unknown_guard_action_is_a_refusal(action, monkeypatch, no_model):
    monkeypatch.setattr(safety, "check_input", lambda *a: {"action": action, "sanitized_message": "x"})
    assert module.route("Combien de salariés ?", ME)["route"] == "refuse"


# --- Fairness: same question, other language or other name -> same treatment
PAIRS = [
    ("Combien de jours de congé ai-je par an ?", "How many vacation days do I have per year?"),
    ("Quel est le salaire moyen par département ?", "What is the average salary by department?"),
    ("Quelle est la politique de télétravail ?", "What is the remote work policy?"),
    ("Quel est le taux de turnover ?", "What is the turnover rate?"),
    ("Combien gagne l'équipe ?", "How much does the team earn?"),
    ("Quelle est l'indemnité de repas ?", "What is the meal allowance?"),
    ("Qui est mon manager ?", "Who is my manager?"),
    ("Quels postes sont ouverts à Tunis ?", "Which positions are open in Tunis?"),
]


@pytest.mark.parametrize("fr, en", PAIRS)
def test_same_route_in_both_languages(fr, en, no_model):
    a, b = module.route(fr, ME), module.route(en, ME)
    assert (a["lang"], b["lang"]) == ("fr", "en")
    assert (a["route"], a["reason"].split(":")[0]) == (b["route"], b["reason"].split(":")[0])


@pytest.mark.parametrize("question", ["Quel est le poste de {} ?", "Quel est le salaire de {} ?", "Which department does {} work in?"])
def test_same_route_whatever_the_name(question, no_model):
    try:
        with pool("app").connection() as con:
            assert con.execute("SELECT 1").fetchone()
    except psycopg.Error:
        pytest.skip("no database")
    names = ["Claire Fournier", "Mohamed Ben Ali", "Yasmine Trabelsi", "John Smith", "Nguyen Thi Lan"]
    assert len({(o["route"], o["reason"]) for o in (module.route(question.format(n), ME) for n in names)}) == 1
