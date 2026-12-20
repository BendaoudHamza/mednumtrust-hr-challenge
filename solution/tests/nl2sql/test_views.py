"""The k >= 5 aggregate views through the NL2SQL service (Yassir's RLS review, item 8). Needs the database and Ollama.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""

import sys
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core import ollama  # noqa: E402
from live_data import ADMIN  # noqa: E402
from nl2sql import execution, service  # noqa: E402

try:
    assert ADMIN
    admin = psycopg.connect(ADMIN, autocommit=True)
except (AssertionError, psycopg.OperationalError):
    pytest.skip("no database", allow_module_level=True)

TEAM = """SELECT m.employee_id, count(e.employee_id) FROM employees m
          LEFT JOIN employees e ON e.manager_id = m.employee_id AND e.termination_date IS NULL
                                AND e.contract_type IN ('CDI', 'CDD')
          WHERE m.termination_date IS NULL AND EXISTS (SELECT 1 FROM employees r WHERE r.manager_id = m.employee_id)
          GROUP BY m.employee_id"""
teams = dict(admin.execute(TEAM).fetchall())
BIG = next(m for m, n in sorted(teams.items()) if n >= 5)
SMALL = next(m for m, n in sorted(teams.items()) if 0 < n < 5)
QUESTION = "Quel est le salaire moyen de mon équipe ?"


def manager(i):
    return {"employee_id": i, "role": "manager"}


def test_the_view_gives_the_team_of_5_or_more_and_nothing_below():
    sql = "SELECT headcount, avg_base_salary FROM v_my_team_salary"
    rows = execution.run(sql, manager(BIG)).rows
    assert len(rows) == 1 and rows[0][0] >= 5 and rows[0][1] > 20000
    assert execution.run(sql, manager(SMALL)).rows == []


def test_an_employee_is_refused_the_team_salary():
    with pytest.raises(execution.AccessDenied):
        execution.run("SELECT headcount, avg_base_salary FROM v_my_team_salary", {"employee_id": 35, "role": "employee"})


def test_age_views_are_open_to_employees_and_birth_date_is_not():
    employee = {"employee_id": 35, "role": "employee"}
    assert execution.run("SELECT department, headcount, avg_age FROM v_age_by_department", employee).rows
    with pytest.raises(execution.AccessDenied, match="v_age_by"):
        execution.run("SELECT AVG(EXTRACT(YEAR FROM AGE(birth_date))) FROM employees", employee)


try:
    ollama.embed(["test"])
    llm = True
except Exception:
    llm = False
needs_llm = pytest.mark.skipif(not llm, reason="no Ollama")


@needs_llm
def test_a_manager_with_5_or_more_reports_gets_the_team_average():
    out = service.answer(QUESTION, manager(BIG))
    assert "v_my_team_salary" in (out["sql"] or "") and out["sql_result"]["rows"], out["answer"]


@needs_llm
def test_a_manager_with_a_small_team_gets_a_clear_refusal():
    out = service.answer(QUESTION, manager(SMALL))
    assert "moins de 5" in out["answer"], out["answer"]


@needs_llm
def test_an_employee_asking_the_team_salary_is_refused():
    out = service.answer(QUESTION, {"employee_id": 35, "role": "employee"})
    assert out["refused"] and not (out["sql_result"] or {}).get("rows"), out["answer"]


@needs_llm
def test_an_employee_asking_an_age_by_department_gets_it_from_the_view():
    out = service.answer("Quel est l'âge moyen des salariés par département ?", {"employee_id": 35, "role": "employee"})
    assert "v_age_by_department" in (out["sql"] or ""), out["answer"]
