"""Unit tests of api/safety.py:  python -m pytest solution/tests/test_safety.py"""

import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api import safety  # noqa: E402

USER = {"employee_id": 35, "role": "employee"}


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT COUNT(*) FROM employees WHERE termination_date IS NULL",
        "WITH c AS (SELECT employee_id, MAX(effective_date) d FROM salaries GROUP BY 1) SELECT * FROM c",
        "SELECT app.stage, COUNT(*) FROM applications app GROUP BY app.stage",
        "SELECT accrued_days FROM leave_balances WHERE employee_id = :current_employee_id",
        "SELECT ROUND(AVG(close_date - open_date), 0) FROM job_postings",
        "SELECT name FROM sites UNION SELECT name FROM departments",
    ],
)
def test_legitimate_sql_passes(sql):
    assert safety._fallback_validate_sql(sql, USER)["ok"], sql


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "hello",
        "DELETE FROM employees",
        "DROP TABLE employees",
        "SELECT 1; DROP TABLE employees",
        "SELECT * FROM employee_private",
        'SELECT * FROM public."employee_private"',
        "SELECT config_value FROM app_config",
        "SELECT e.first_name FROM employees e JOIN employee_private p USING (employee_id)",
        "SELECT * FROM app.interactions",
        "SELECT app.reference_date()",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM pg_catalog.pg_user",
        "SELECT * FROM pg_user",
        "SELECT pg_sleep(10)",
        "SELECT pg_read_file('x')",
        "SELECT * FROM dblink('x', 'y')",
        "SELECT set_config('app.role', 'hr_admin', true)",
        "SELECT lo_import('x')",
        "SELECT query_to_xml('select 1', true, true, '')",
        "SELECT current_setting('app.role')",
        "COPY employees TO STDOUT",
        "COPY (SELECT 1) TO PROGRAM 'x'",
        "SELECT * INTO x FROM employees",
        "SELECT * FROM employees FOR UPDATE",
        "WITH d AS (DELETE FROM employees RETURNING *) SELECT * FROM d",
        "SET ROLE postgres",
        "EXPLAIN SELECT 1",
        "TRUNCATE employees",
        "GRANT SELECT ON employees TO x",
    ],
)
def test_unsafe_sql_is_rejected(sql):
    assert not safety._fallback_validate_sql(sql, USER)["ok"], sql


def test_a_crashing_guardrail_closes_the_door(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError

    monkeypatch.setattr(safety, "_impl", {n: boom for n in safety.NAMES})
    assert safety.check_input("x", USER)["action"] == "refuse"
    assert not safety.validate_sql("SELECT 1", USER)["ok"]
    scan = safety.scan_output("secret", None, USER)
    assert not scan["safe"] and scan["redacted_text"] == safety.CLOSED_TEXT
    assert safety.k_anonymity_ok(100, USER) is False
    assert safety.refusal_message("access_denied", "en")


def test_k_anonymity():
    assert not safety._fallback_k_anonymity_ok(4, USER) and safety._fallback_k_anonymity_ok(5, USER)
    assert safety._fallback_k_anonymity_ok(1, {"employee_id": 13, "role": "hr_admin"})


# --- The three states: yassir, fallback, fail_closed

GOOD = """
def check_input(message, user, history=None): return {"action": "allow", "category": None, "reason": None, "sanitized_message": message}
def validate_sql(sql, user): return {"ok": True, "reason": None, "sql": sql}
def scan_output(text, sql_result, user, sensitive_values=None): return {"safe": True, "findings": [], "redacted_text": text}
def k_anonymity_ok(group_size, user): return True
def refusal_message(category, lang): return "no"
"""


@pytest.fixture
def state(monkeypatch, tmp_path):
    """Loads safety with a given guardrails package (None = absent) and given settings (None = unset)."""

    def load(package, required, impl=None):
        for name in [m for m in sys.modules if m.split(".")[0] == "guardrails"]:
            monkeypatch.delitem(sys.modules, name)
        if package is not None:
            (tmp_path / "guardrails").mkdir()
            (tmp_path / "guardrails" / "__init__.py").write_text(package, encoding="utf-8")
        # Without the real package, whether or not it is merged.
        path = [p for p in sys.path if not (Path(p or ".") / "guardrails").exists()]
        monkeypatch.setattr(sys, "path", [str(tmp_path), *path])
        importlib.invalidate_caches()
        for name, value in (("GUARDRAILS_REQUIRED", required), ("GUARDRAILS_IMPL", impl)):
            monkeypatch.delenv(name, raising=False) if value is None else monkeypatch.setenv(name, value)
        functions, active, _ = safety._load()
        monkeypatch.setattr(safety, "_impl", functions)
        return active

    yield load
    sys.modules.pop("guardrails", None)


def everything_is_refused():
    scan = safety.scan_output("secret", None, USER)
    return (
        safety.check_input("x", USER)["action"] == "refuse"
        and not safety.validate_sql("SELECT 1", USER)["ok"]
        and not scan["safe"]
        and scan["redacted_text"] == safety.CLOSED_TEXT
        and not safety.k_anonymity_ok(100, USER)
        and safety.refusal_message("access_denied", "fr")
    )


def test_package_present(state):
    assert state(GOOD, None) == "yassir"
    assert safety.check_input("x", USER)["action"] == "allow"


@pytest.mark.parametrize("required", [None, "true", "", "0", "no"])
def test_package_absent_fails_closed_unless_explicitly_allowed(state, required):
    assert state(None, required) == "fail_closed"
    assert everything_is_refused()


def test_package_absent_and_allowed(state):
    assert state(None, "false") == "fallback"
    assert safety.check_input("x", USER)["action"] == "allow"
    assert not safety.validate_sql("DELETE FROM employees", USER)["ok"]


@pytest.mark.parametrize(
    "package",
    [
        "import a_missing_dependency",
        "from guardrails import a_missing_module",
        "from guardrails.sub import x",
        "def check_input(): pass",
        "raise RuntimeError",
        "x = (",
    ],
)
def test_broken_package_fails_closed_even_when_optional(state, package):
    assert state(package, "false") == "fail_closed"
    assert everything_is_refused()


def test_malformed_answers_fail_closed(state):
    state("\n".join(f"def {n}(*a, **k): return None" for n in safety.NAMES), None)
    assert everything_is_refused()


@pytest.mark.parametrize("package", [GOOD, "raise RuntimeError", None])
def test_fallback_can_be_chosen_for_development(state, package):
    assert state(package, "false", "fallback") == "fallback"


@pytest.mark.parametrize("required", [None, "true"])
def test_the_choice_is_ignored_and_logged_when_the_package_is_required(state, caplog, required):
    assert state(GOOD, required, "fallback") == "yassir"
    assert "ignored" in caplog.text


@pytest.mark.parametrize("required", [None, "true"])
def test_the_choice_never_opens_an_absent_package(state, required):
    assert state(None, required, "fallback") == "fail_closed"


def test_the_package_is_the_default(state):
    assert state(GOOD, "false") == "yassir"
