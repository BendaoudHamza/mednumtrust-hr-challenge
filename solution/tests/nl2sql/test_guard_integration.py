"""Integration of guardrails 2b/2c: categories of validate_sql, rounding of the rows, history for the input guard.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from api import safety  # noqa: E402
from memory import session  # noqa: E402
from nl2sql import execution, generation, service  # noqa: E402

HR = {"employee_id": 13, "role": "hr_admin"}


@pytest.mark.parametrize(
    "value, shown",
    [
        (Decimal("52345.678912"), 52345.68),
        (Decimal("0.0123456"), 0.0123),
        (Decimal("12"), 12),
        (1.6000000000000001, 1.6),
        (72000.0, 72000.0),
        (0.333333333, 0.3333),
    ],
)
def test_averages_are_rounded(value, shown):
    assert execution._json(value) == shown


@pytest.fixture
def model(monkeypatch):
    """A model that writes the same query each time, and counts how often it is asked."""
    calls = []

    def generate(system, prompt, model=None, temperature=0):
        calls.append(prompt)
        return "SELECT COUNT(*) FROM employees WHERE termination_date IS NULL", "", {"prompt_tokens": 0, "completion_tokens": 0}

    monkeypatch.setattr(generation, "generate", generate)
    return calls


def verdicts(monkeypatch, *answers):
    queue = list(answers)
    monkeypatch.setattr(
        safety, "validate_sql", lambda sql, user: queue.pop(0) if queue else {"ok": True, "reason": None, "category": None, "sql": sql}
    )


def test_access_is_refused_without_a_second_try(model, monkeypatch):
    verdicts(monkeypatch, {"ok": False, "reason": "own_salary_only", "category": "access", "sql": None})
    out = service.answer("Combien de salariés actifs ?", HR)
    assert out["refused"] and len(model) == 1 and out["sql"] is None


def test_a_missing_category_counts_as_access(model, monkeypatch):
    monkeypatch.setattr(
        safety, "_impl", {**safety._impl, "validate_sql": lambda sql, user: {"ok": False, "reason": "new_reason", "sql": None}}
    )
    out = service.answer("Combien de salariés actifs ?", HR)
    assert out["refused"] and len(model) == 1


def test_sql_mistakes_are_corrected_with_the_hint(model, monkeypatch):
    verdicts(monkeypatch, {"ok": False, "reason": "unknown_column", "category": "sql", "sql": None})
    monkeypatch.setattr(safety, "sql_hint", lambda reason: f"HINT FOR {reason}")
    out = service.answer("Combien de salariés actifs ?", HR)
    assert out["status"] == "ok" and len(model) == 2 and "HINT FOR unknown_column" in model[1]


def test_fallback_validator_gives_categories():
    assert safety._fallback_validate_sql("SELEC x FROM", HR)["category"] in ("sql", "access")
    assert safety._fallback_validate_sql("SELECT * FROM employee_private", HR)["category"] == "access"
    assert safety._fallback_validate_sql("SELECT pg_sleep(1)", HR)["category"] == "sql"
    assert safety._fallback_validate_sql("SELECT 1", HR)["category"] is None
    assert "\x1b" not in safety._fallback_validate_sql("SELECT (a FROM employees WHERE x = 'y'", HR)["reason"]


def test_the_end_of_a_long_answer_reaches_the_guard():
    answer = "Voici la liste. " + "x" * 2000 + " Voulez-vous voir son salaire ?"
    turn = session.Turn("Qui est Claire ?", "Qui est Claire ?", "sql", answer, False, False)
    content = session.guard_history([turn])[1]["content"]
    assert content.startswith("Voici la liste.") and content.endswith("Voulez-vous voir son salaire ?") and len(content) < 520
