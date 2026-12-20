"""Pure functions of nl2sql: no database, no model."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from router.rules import is_data_question  # noqa: E402
from nl2sql import checks, generation, phrasing, source  # noqa: E402
from nl2sql.execution import Outcome  # noqa: E402
from nl2sql.text import language, main_clause, normalize  # noqa: E402

COLUMNS = {"employees": {"employee_id", "first_name", "site_id"}, "leave_requests": {"employee_id", "start_date"}, "salary_grid": {"grade"}}


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT COUNT(*) FROM employees WHERE hire_date < CURRENT_DATE",
        "SELECT AGE(hire_date) FROM employees",
        "SELECT COUNT(*) FROM employees WHERE hire_date < now()",
        "SELECT COUNT(*) FROM t WHERE d < CURRENT_TIMESTAMP",
        "SELECT COUNT(*) FROM employees WHERE hire_date < 'today'::date",
    ],
)
def test_the_clock_becomes_the_reference_date(sql):
    fixed = checks.freeze_clock(sql)
    assert "2026-12-01" in fixed
    assert not any(w in fixed.lower() for w in ("current_", "now(", "'today'"))


def test_alias_repair():
    assert "e.first_name" in checks.repair_aliases(
        "SELECT l.first_name FROM employees e JOIN leave_requests l ON l.employee_id = e.employee_id", COLUMNS
    )
    assert "g.grade" in checks.repair_aliases("SELECT salary_grid.grade FROM salary_grid g", COLUMNS)
    for sql in (
        "SELECT e.employee_id FROM employees e",
        "SELECT c.x FROM c",
        "SELECT l.first_name FROM leave_requests l JOIN employees a ON 1 = 1 JOIN employees b ON 1 = 1",
    ):
        assert checks.repair_aliases(sql, COLUMNS) == sql  # correct, unknown, or two possibilities


@pytest.mark.parametrize(
    "sql,question,invented",
    [
        ("SELECT 1 FROM sites s WHERE s.city = 'Paris'", "Combien d'ETP dans la data ?", True),
        ("SELECT 1 FROM sites s WHERE s.city = 'Lyon'", "Combien d'ETP à Lyon ?", False),
        ("SELECT 1 FROM leave_requests WHERE start_date >= '2025-01-01'", "Congés en attente ?", True),
        ("SELECT 1 FROM leave_requests WHERE start_date >= '2025-01-01'", "Congés en 2025 ?", False),
        ("SELECT 1 FROM leave_requests WHERE start_date >= '2025-01-01'", "Congés de l'année dernière ?", False),
        ("SELECT 1 FROM employees WHERE last_name = 'Ouali'", "Qui est mon manager ?", True),
        ("SELECT 1 FROM trainings WHERE mandatory = 1", "Taux de complétion ?", True),
    ],
)
def test_invented_filters(sql, question, invented):
    assert bool(checks.invented_filter(sql, question)) == invented


def test_select_star():
    assert checks.style_problem("SELECT * FROM employees")
    assert not checks.style_problem("SELECT COUNT(*) FROM employees")


def test_numbers_use_ordinary_spaces():
    assert phrasing.cell(70215, "avg_salary", "fr") == "70 215 €"
    assert phrasing.cell(2026, "year", "fr") == "2026"
    assert phrasing.cell(12.5, "rate", "fr") == "12,5 %" and phrasing.cell(12.5, "rate", "en") == "12.5 %"
    text = phrasing.build(Outcome(["title", "n"], [["a", 12345.678], ["b", None]]), "", "q", "fr")
    assert "\u202f" not in text and "\xa0" not in text and "12 345,68" in text


@pytest.mark.parametrize(
    "sentence",
    [
        "Il y a 42 personnes.",
        "<script>{value}</script>",
        "{value} {other}",
        "[x](http://x) {value}",
        "no placeholder",
    ],
)
def test_the_model_cannot_state_a_figure_or_markup(sentence):
    assert phrasing.safe_sentence(sentence, "Combien de personnes ?", True) is None
    answer = phrasing.build(Outcome(["n"], [[195]]), sentence, "Combien de personnes ?", "fr")
    assert answer == "Résultat : 195."


def test_empty_result_is_said():
    assert phrasing.build(Outcome(["n"], []), "Voici", "q", "fr").startswith("Aucun résultat")


@pytest.mark.parametrize(
    "text,sql,sentence",
    [
        ("```sql\nSELECT 1;\n```\nSENTENCE: Il y en a {value}.", "SELECT 1", "Il y en a {value}."),
        ("```sql\nSELECT 1\nSENTENCE: Il y en a {n}.\n```", "SELECT 1", "Il y en a {value}."),
        ("SELECT 1\nSENTENCE: x", "SELECT 1", "x"),
        ("NOT_COVERED", None, ""),
        ("```sql\nNOT_COVERED\n```", None, ""),
    ],
)
def test_model_output_parsing(monkeypatch, text, sql, sentence):
    monkeypatch.setattr(generation.ollama, "chat", lambda *a, **k: (text, {}))
    assert generation.generate("", "")[:2] == (sql, sentence)


def test_text_helpers():
    assert normalize("Bonjour, peux-tu me dire l'effectif ?") == "me dire l effectif"
    assert main_clause("Effectif au 1er janvier 2025 à Lyon", ["Lyon"]) == "effectif a"
    assert language("How many employees are in Lyon?") == "en" and language("Combien de salariés à Lyon ?") == "fr"


def test_the_knowledge_base_hides_the_restricted_tables():
    docs = source.table_documents()
    assert len([d for d in docs if not d.startswith("v_")]) == 14 and len(docs) == 17
    assert "employee_private" not in str(docs) and "app_config" not in str(docs)


def test_routing_rule():
    assert is_data_question("combien de salaries actifs") and is_data_question("what is the turnover rate")
    assert not is_data_question("combien de jours de conge ai je pour mon mariage")
    assert not is_data_question("bonjour")
