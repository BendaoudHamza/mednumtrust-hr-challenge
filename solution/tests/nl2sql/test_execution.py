"""Who may ask for what, before the database has its say. Needs the database (docker compose up)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core.database import pool, reader  # noqa: E402
from nl2sql import execution  # noqa: E402

try:
    with pool("app").connection():
        pass
except Exception:
    pytest.skip("no database", allow_module_level=True)

EMPLOYEE, MANAGER, HR = ({"employee_id": i, "role": r} for i, r in ((35, "employee"), (25, "manager"), (13, "hr_admin")))
ME = ":current_employee_id"


def test_own_rows():
    out = execution.run(f"SELECT DISTINCT s.employee_id FROM salaries s WHERE s.employee_id = {ME}", EMPLOYEE)
    assert out.rows == [[35]]


@pytest.mark.parametrize("user,sql,people", [
    (EMPLOYEE, "SELECT AVG(base_salary) FROM salaries", ()),
    (EMPLOYEE, f"SELECT base_salary FROM salaries WHERE employee_id = {ME} OR TRUE", ()),
    (EMPLOYEE, f"SELECT AVG(s.base_salary) FROM salaries s JOIN employees e USING (employee_id) WHERE e.department_id = "
               f"(SELECT department_id FROM employees WHERE employee_id = {ME})", ()),
    (EMPLOYEE, f"SELECT base_salary FROM salaries WHERE employee_id = {ME}", (40,)),
    (EMPLOYEE, "SELECT birth_date FROM employees", ()),
    (EMPLOYEE, "SELECT COUNT(*) FROM leave_requests", ()),
    (MANAGER, f"SELECT s.base_salary FROM salaries s JOIN employees e USING (employee_id) WHERE e.manager_id = {ME}", ()),
    (MANAGER, "SELECT AVG(rating) FROM performance_reviews", ()),
])
def test_out_of_scope_is_refused_not_silently_reduced(user, sql, people):
    with pytest.raises(execution.AccessDenied):
        execution.run(sql, user, people)


def test_hr_never_gets_a_figure_computed_on_their_own_row_only():
    with reader(**HR) as con:
        temporary = con.execute("SELECT 1 FROM pg_policies WHERE policyname = 'tmp_self_only'").fetchone()
    if temporary:
        with pytest.raises(execution.NotOpenYet):
            execution.run("SELECT COUNT(DISTINCT employee_id) FROM salaries", HR)
    else:
        assert execution.run("SELECT COUNT(DISTINCT employee_id) FROM salaries", HR).rows[0][0] > 200


@pytest.mark.parametrize("sql,allowed", [
    ("SELECT ROUND(AVG((DATE '2026-12-01' - birth_date) / 365.25), 1) FROM employees", True),
    ("SELECT COUNT(*) FROM employees WHERE birth_date < '1980-01-01'", True),
    ("SELECT first_name, last_name FROM employees ORDER BY birth_date LIMIT 1", False),
    ("SELECT birth_date FROM employees WHERE employee_id = 40", False),
    ("SELECT employee_id, MAX(birth_date) FROM employees GROUP BY employee_id", False),
])
def test_birth_dates_only_in_aggregates_even_for_hr(sql, allowed):
    if allowed:
        assert execution.run(sql, HR).rows
    else:
        with pytest.raises(execution.AccessDenied):
            execution.run(sql, HR)
