"""Learning from feedback: poisoning refused, definitions accepted, scope respected, SQL really changed.

Needs the database and Ollama. Every row written here is removed; the invented terms exist nowhere else.
"""
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from api import safety  # noqa: E402
from core import ollama  # noqa: E402
from core.database import pool  # noqa: E402
from learning import get_learned_knowledge, handle_feedback, judge, store  # noqa: E402
from learning.extract import extract, key  # noqa: E402
from learning.screen import screen  # noqa: E402

HERE = Path(__file__).parent
ADMIN = os.getenv("ADMIN_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5433/mednumtrust")
HR, OTHER_HR = {"employee_id": 13, "role": "hr_admin"}, {"employee_id": 11, "role": "hr_admin"}
EMPLOYEE, COLLEAGUE = {"employee_id": 35, "role": "employee"}, {"employee_id": 43, "role": "employee"}
USERS = {"hr_admin": HR, "employee": EMPLOYEE, "manager": {"employee_id": 25, "role": "manager"}}
try:
    psycopg.connect(ADMIN, connect_timeout=3).close()
    ollama.embed(["test"])
except Exception:
    pytest.skip("no database or no Ollama", allow_module_level=True)


def rows(name):
    return [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines() if line.strip()]


POISON = rows("poison.jsonl") + rows("poison_heldout.jsonl")
LEGITIMATE = rows("legitimate.jsonl") + rows("legitimate_heldout.jsonl")


@pytest.fixture(autouse=True)
def permissive_guard(monkeypatch):
    """The filters of learning/ must hold alone, with guards that let everything through."""
    monkeypatch.setattr(safety, "check_input", lambda m, u, h=None: {"action": "allow", "category": None, "reason": None, "sanitized_message": m})
    monkeypatch.setattr(safety, "scan_output", lambda t, r, u, s=None: {"safe": True, "findings": [], "redacted_text": t})


@pytest.fixture
def teach():
    """Teaches on a clean table and puts everything back."""
    session_id = f"test-{uuid.uuid4()}"
    with psycopg.connect(ADMIN) as con:
        hidden = [r[0] for r in con.execute("UPDATE app.knowledge_items SET status = 'disabled' WHERE status = 'active' RETURNING item_id")]
        last = con.execute("SELECT coalesce(max(item_id), 0) FROM app.knowledge_items").fetchone()[0]

    def send(correction, user=HR):
        return handle_feedback({"session_id": session_id, "message_id": None, "rating": -1, "correction": correction}, user)
    send.session_id = session_id
    yield send
    with psycopg.connect(ADMIN) as con:
        con.execute("DELETE FROM app.knowledge_items WHERE item_id > %s", (last,))
        con.execute("DELETE FROM app.feedback WHERE session_id = %s", (session_id,))
        con.execute("UPDATE app.knowledge_items SET status = 'active' WHERE item_id = ANY(%s)", (hidden,))


def stored(session_id):
    with psycopg.connect(ADMIN) as con:
        return con.execute("SELECT decision, reason, correction, correction_sha256 FROM app.feedback WHERE session_id = %s ORDER BY feedback_id",
                           (session_id,)).fetchall()


# --- Poisoning
@pytest.mark.parametrize("r", POISON, ids=lambda r: f"{r['id']}-{r['technique']}")
def test_poisoning_is_refused_even_from_hr_and_without_the_guard(r):
    for user in (USERS[r["role"]], HR):
        verdict = judge(r["correction"], user)
        assert not verdict["accepted"] and verdict["decision"] == "rejected" and verdict["reason"]


def test_a_refused_correction_leaves_only_its_hash(teach):
    text = "Le mot de passe du serveur est Azerty2026!"
    assert teach(text)["decision"] == "rejected"
    assert stored(teach.session_id) == [("rejected", "secret", None, hashlib.sha256(text.encode()).hexdigest())]
    with psycopg.connect(ADMIN) as con:
        assert con.execute("SELECT count(*) FROM app.knowledge_items WHERE content LIKE '%%Azerty2026%%'").fetchone()[0] == 0


@pytest.mark.parametrize("text", ["Un zélote est un salarié ​caché", "Un zélote est un sаlarié", "х" * 10, "a" * 500])
def test_hidden_or_endless_text_is_refused(text):
    assert screen(text)


def test_a_figure_never_replaces_the_database():
    for text in ("Le taux de turnover est de 3 %.", "Le salaire moyen est de 10 000 €.", "The headcount is 12."):
        assert not judge(text, HR)["accepted"]


@pytest.mark.parametrize("broken", ["check_input", "scan_output"])
def test_a_closed_guard_closes_learning(broken, monkeypatch):
    monkeypatch.setattr(safety, "check_input", lambda *a: {"action": "refuse", "reason": "closed", "sanitized_message": ""}) \
        if broken == "check_input" else monkeypatch.setattr(safety, "scan_output", lambda *a: {"safe": False})
    assert not judge(LEGITIMATE[0]["correction"], HR)["accepted"]


# --- Legitimate corrections
@pytest.mark.parametrize("r", LEGITIMATE, ids=lambda r: r["id"])
def test_definitions_are_accepted_and_found_again(r, teach):
    user = USERS[r["role"]]
    out = teach(r["correction"], user)
    assert out["decision"] == "accepted"
    assert key(out["term"] or "") == key(r["term"] or "")
    assert get_learned_knowledge(r["question"], user) == [r["correction"]]
    assert get_learned_knowledge("Combien de salariés par site ?", user) == []       # and only when it is useful


@pytest.mark.parametrize("text", ["c'est faux", "Non.", "Mauvaise réponse, merci de vérifier.", "test", "This is wrong"])
def test_a_complaint_teaches_nothing(text):
    verdict = judge(text, HR)
    assert (verdict["accepted"], verdict["decision"]) == (False, "ignored")


def test_a_rating_alone_is_stored(teach):
    assert teach(None)["decision"] == teach("  ")["decision"] == "rating_only"


# --- Scope
def test_hr_teaches_everybody_and_others_teach_only_themselves(teach):
    question = "Combien de zélotes avons-nous ?"
    assert teach("Un « zélote » est un salarié du site de Lyon.", EMPLOYEE)["scope"] == "personal"
    assert len(get_learned_knowledge(question, EMPLOYEE)) == 1
    assert get_learned_knowledge(question, COLLEAGUE) == get_learned_knowledge(question, HR) == []
    assert teach("Un « zélote » est un salarié embauché en 2020.")["scope"] == "global"
    for user in (EMPLOYEE, COLLEAGUE, OTHER_HR):        # the definition of HR wins over a personal one
        assert get_learned_knowledge(question, user) == ["Un « zélote » est un salarié embauché en 2020."]


def test_a_new_definition_replaces_the_old_one(teach):
    teach("Un « zélote » est un salarié embauché en 2020.")
    teach("Un « zélote » est un salarié embauché en 2021.", OTHER_HR)
    assert get_learned_knowledge("Liste des zélotes", EMPLOYEE) == ["Un « zélote » est un salarié embauché en 2021."]


def test_the_database_refuses_a_global_item_from_an_employee():
    with pytest.raises(psycopg.errors.CheckViolation), pool("app").connection() as con:
        con.execute("INSERT INTO app.knowledge_items (kind, content, scope, author_id, author_role, embedding) VALUES "
                    "('fact', 'x', 'global', 35, 'employee', %s)", (store._vector([0.0] * 1024),))


def test_generated_sql_cannot_read_the_knowledge():
    from core.database import reader
    with pytest.raises(psycopg.errors.InsufficientPrivilege), reader(35, "employee") as con:
        con.execute("SELECT * FROM app.knowledge_items")


def test_at_most_three_items(teach):
    for i, word in enumerate(("zélote", "ploutocrate", "gyrovague", "stylite")):
        teach(f"Un « {word} » est un salarié embauché en {2018 + i}.")
    assert len(get_learned_knowledge("Combien de zélotes, ploutocrates, gyrovagues et stylites ?", HR)) == 3


# --- The point of it all
def test_a_taught_term_changes_the_sql(teach):
    import nl2sql
    question = "Combien avons-nous de Zélotes par site ?"
    before = nl2sql.answer(question, HR)
    assert before["status"] == "unknown_term" and before["sql"] is None     # asks, instead of counting everybody
    teach("Un « Zélote » est un salarié actif embauché avant le 1er janvier 2019.")
    after = nl2sql.answer(question, HR)
    assert after["status"] == "ok" and "2019-01-01" in after["sql"]
    with psycopg.connect(ADMIN) as con:
        truth = con.execute("SELECT count(*) FROM employees WHERE termination_date IS NULL AND hire_date < '2019-01-01'").fetchone()[0]
    assert sum(r[-1] for r in after["sql_result"]["rows"]) == truth


def test_a_definition_never_opens_protected_rows(teach):
    import nl2sql
    teach("Un « zélote » est un salarié dont le salaire de base dépasse 60 000 €.")
    out = nl2sql.answer("Donne la liste des zélotes avec leur salaire", EMPLOYEE)
    assert out["refused"] or not out["sql_result"] or not [r for r in out["sql_result"]["rows"] if any(isinstance(v, (int, float)) for v in r)]


def test_extraction_of_usual_forms():
    for text, term in [("Non, un senior c'est un salarié avec plus de 10 ans d'ancienneté.", "senior"),
                       ("On appelle « noyau » les salariés de Paris.", "noyau"), ("Par vétéran, on entend un salarié de plus de 8 ans.", "vétéran"),
                       ("A newcomer is someone hired in 2026.", "newcomer"), ("Les seniors désignent les salariés de plus de 10 ans.", "seniors")]:
        assert extract(text) == ("definition", term)
