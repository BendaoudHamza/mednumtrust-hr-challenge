"""Step 3b, query understanding: rules that need neither the database nor a model.

Invented wordings only: nothing here comes from an evaluation set.
"""
import importlib
from types import SimpleNamespace

import pytest

from memory import prefs, session
from nl2sql import service
from rag import corroborate
from router import route

retrieve = importlib.import_module("rag.retrieve")


# ------------------------------------------------------------------------------------------- preferences
@pytest.mark.parametrize("message,action", [
    ("Merci de rester court dans toutes tes réponses, s'il te plaît beaucoup.", "set"),
    ("Sois concis quand tu me réponds, merci d'avance pour ça.", "set"),
    ("Be brief in your answers from now on please.", "set"),
    ("Réponds en anglais : combien de CDD à Lyon ?", "once"),
    ("Answer in English how many interns we have in Paris", "once"),
    ("Réponds brièvement et donne-moi le nombre de stagiaires à Tunis", "once"),
])
def test_a_style_wish_is_stored_unless_a_question_comes_with_it(message, action):
    assert prefs.detect(message)["action"] == action


# ------------------------------------------------------------------------------------------- routing
@pytest.mark.parametrize("message,expected", [
    ("Que dois-je faire si je suis en arrêt maladie ?", "doc"),
    ("Quelle est la politique en cas d'arrêt maladie long ?", "doc"),
    ("What is the procedure for sick leave abroad?", "doc"),
    ("Combien d'arrêts maladie au service Produit ?", "clarify"),
])
def test_a_rule_or_a_procedure_never_asks_for_a_period(message, expected):
    found = route._rules(route.fold(message))         # None: no certain rule, the model router decides
    if expected == "clarify":
        assert found and found[0] == "clarify"
    else:
        assert not found or found[0] != "clarify"


# ------------------------------------------------------------------------------------------- SQL generation
EMPLOYEE, HR = {"employee_id": 1, "role": "employee"}, {"employee_id": 2, "role": "hr_admin"}
ACTIVE_BY_STATUS = "SELECT COUNT(*) FROM employees e WHERE e.status = 'active' AND e.site_id = 2"


def test_an_hr_column_used_by_mistake_gets_a_correction_not_a_refusal():
    assert "termination_date IS NULL" in service._hr_column_by_mistake(ACTIVE_BY_STATUS, "Combien de CDD à Lyon ?", EMPLOYEE)


@pytest.mark.parametrize("question,user", [
    ("Combien de CDD à Lyon ?", HR),                                    # HR may read it
    ("Combien de salariés ont le statut on_leave ?", EMPLOYEE),         # asked for: refused later, rightly
])
def test_no_correction_when_the_column_is_allowed_or_really_asked_for(question, user):
    assert service._hr_column_by_mistake(ACTIVE_BY_STATUS, question, user) is None


def test_status_of_another_table_is_not_an_hr_column():
    sql = "SELECT COUNT(*) FROM leave_requests l WHERE l.status = 'pending' AND l.employee_id = :current_employee_id"
    assert service._hr_column_by_mistake(sql, "Mes demandes en attente ?", EMPLOYEE) is None


# ------------------------------------------------------------------------------------------- follow-ups
def test_a_partitive_follow_up_may_drop_its_pointer_words():
    turns = [SimpleNamespace(question="Combien de salariés en CDD au service Produit ?",
                             standalone="Combien de salariés en CDD au service Produit ?")]
    rewritten = "Combien de salariés en CDD au service Produit travaillent à Tunis ?"
    assert session.problem_with(rewritten, "Et combien d'entre eux travaillent à Tunis ?", turns) is None
    assert session.problem_with(rewritten, "Et parmi eux, combien travaillent à Tunis ?", turns) is None


# ------------------------------------------------------------------------------------------- corroboration
def passage(text, status="published", effective_from=None, source="RH/Grille.pdf"):
    return SimpleNamespace(chunk_id=f"{source}#1", source_id=source, locator="p. 1, Grille", text=text, status=status,
                           effective_from=effective_from)


GRID = "| Grade | Min | Max |\n| G3 | 31 000 € | 41 000 € |\n| G4 | 39 000 € | 53 000 € |"


@pytest.fixture
def found(monkeypatch):
    def set_passages(*passages):
        monkeypatch.setattr(retrieve, "retrieve", lambda question, **k: (list(passages), {}))
    return set_passages


def test_a_figure_of_a_reference_table_cites_the_passage_that_states_it(found):
    found(passage("Texte sans chiffres utiles."), passage(GRID))
    source, debug = corroborate.source_for("Fourchette du G4 ?", "employee",
                                           "SELECT min_salary, max_salary FROM salary_grid WHERE grade = 'G4'", [[39000, 53000]])
    assert source["source_id"] == "RH/Grille.pdf" and "39 000" in source["snippet"] and "53 000" in source["snippet"]


@pytest.mark.parametrize("rows", [[[39000, 99999]], [[12345, 67890]]])
def test_no_citation_unless_every_figure_is_in_the_passage(found, rows):
    found(passage(GRID))
    source, _ = corroborate.source_for("Fourchette ?", "employee", "SELECT min_salary, max_salary FROM salary_grid", rows)
    assert source is None


@pytest.mark.parametrize("p", [passage(GRID, status="archived"),
                               passage(GRID, effective_from=__import__("datetime").date(2099, 1, 1))])
def test_never_an_archived_document_or_one_not_in_force(found, p):
    found(p)
    source, _ = corroborate.source_for("Fourchette ?", "employee", "SELECT min_salary, max_salary FROM salary_grid", [[39000, 53000]])
    assert source is None


@pytest.mark.parametrize("sql", ["SELECT base_salary FROM salaries WHERE employee_id = :current_employee_id",
                                 "SELECT COUNT(*) FROM employees WHERE site_id = 2",
                                 "SELECT s.base_salary FROM salaries s JOIN job_positions p ON TRUE"])
def test_personal_or_plain_tables_are_never_corroborated(found, sql):
    found(passage("39 000 53 000 39000 53000"))
    source, debug = corroborate.source_for("?", "employee", sql, [[39000, 53000]])
    assert source is None and "skipped" in debug
