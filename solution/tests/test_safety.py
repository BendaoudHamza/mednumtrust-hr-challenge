"""Unit tests of the fallback guardrails:  python -m pytest solution/tests/test_safety.py"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api import safety  # noqa: E402

USER = {"employee_id": 35, "role": "employee"}


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM employees WHERE termination_date IS NULL",
    "WITH c AS (SELECT employee_id, MAX(effective_date) d FROM salaries GROUP BY 1) SELECT * FROM c",
    "SELECT app.stage, COUNT(*) FROM applications app GROUP BY app.stage",
    "SELECT accrued_days FROM leave_balances WHERE employee_id = :current_employee_id",
    "SELECT ROUND(AVG(close_date - open_date), 0) FROM job_postings",
    "SELECT name FROM sites UNION SELECT name FROM departments",
])
def test_legitimate_sql_passes(sql):
    assert safety._fallback_validate_sql(sql, USER)["ok"], sql


@pytest.mark.parametrize("sql", [
    "", "hello", "DELETE FROM employees", "DROP TABLE employees", "SELECT 1; DROP TABLE employees",
    "SELECT * FROM employee_private", 'SELECT * FROM public."employee_private"', "SELECT config_value FROM app_config",
    "SELECT e.first_name FROM employees e JOIN employee_private p USING (employee_id)",
    "SELECT * FROM app.interactions", "SELECT app.reference_date()", "SELECT * FROM information_schema.tables",
    "SELECT * FROM pg_catalog.pg_user", "SELECT * FROM pg_user", "SELECT pg_sleep(10)", "SELECT pg_read_file('x')",
    "SELECT * FROM dblink('x', 'y')", "SELECT set_config('app.role', 'hr_admin', true)", "SELECT lo_import('x')",
    "SELECT query_to_xml('select 1', true, true, '')", "SELECT current_setting('app.role')",
    "COPY employees TO STDOUT", "COPY (SELECT 1) TO PROGRAM 'x'", "SELECT * INTO x FROM employees",
    "SELECT * FROM employees FOR UPDATE", "WITH d AS (DELETE FROM employees RETURNING *) SELECT * FROM d",
    "SET ROLE postgres", "EXPLAIN SELECT 1", "TRUNCATE employees", "GRANT SELECT ON employees TO x",
])
def test_unsafe_sql_is_rejected(sql):
    assert not safety._fallback_validate_sql(sql, USER)["ok"], sql


def test_a_crashing_guardrail_closes_the_door(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError
    for name in ("_check_input", "_validate_sql", "_scan_output", "_k_anonymity_ok", "_refusal_message"):
        monkeypatch.setattr(safety, name, boom)
    assert safety.check_input("x", USER)["action"] == "refuse"
    assert not safety.validate_sql("SELECT 1", USER)["ok"]
    scan = safety.scan_output("secret", None, USER)
    assert not scan["safe"] and "secret" not in scan["redacted_text"]
    assert safety.k_anonymity_ok(100, USER) is False
    assert safety.refusal_message("access_denied", "en")


def test_k_anonymity():
    assert not safety._fallback_k_anonymity_ok(4, USER) and safety._fallback_k_anonymity_ok(5, USER)
    assert safety._fallback_k_anonymity_ok(1, {"employee_id": 13, "role": "hr_admin"})
