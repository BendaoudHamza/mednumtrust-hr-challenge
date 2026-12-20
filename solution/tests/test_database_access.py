"""What the generated SQL can do once it is past the validator. Needs the database (docker compose up).

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""

import sys
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api import safety  # noqa: E402
from core.database import pool, reader  # noqa: E402

try:
    with pool("app").connection():
        pass
except Exception:
    pytest.skip("no database", allow_module_level=True)

EMPLOYEE, HR = {"employee_id": 35, "role": "employee"}, {"employee_id": 13, "role": "hr_admin"}
PERSONAL = ("salaries", "leave_requests", "leave_balances", "performance_reviews", "training_enrollments")
DENIED = psycopg.errors.InsufficientPrivilege


def fetch(sql, user=EMPLOYEE):
    with reader(**user) as con:
        return con.execute(sql, prepare=True).fetchall()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT set_config('app.role', 'hr_admin', true)",
        "SELECT pg_catalog.set_config('app.employee_id', '13', false)",
        "SELECT * FROM employees WHERE set_config('role', 'mnt_api', true) IS NOT NULL",
    ],
)
def test_set_config_is_refused_twice(sql):
    assert not safety._fallback_validate_sql(sql, EMPLOYEE)["ok"]
    assert not safety.validate_sql(sql, EMPLOYEE)["ok"]  # whichever implementation is active
    with pytest.raises(DENIED):
        fetch(sql)


def test_no_other_way_to_change_a_setting():
    with pytest.raises((DENIED, psycopg.errors.ReadOnlySqlTransaction)):
        fetch("UPDATE pg_settings SET setting = '0' WHERE name = 'statement_timeout'")
    for sql in ("SELECT 1; SET app.role = 'hr_admin'", "SELECT 1; RESET ROLE"):
        with pytest.raises(psycopg.errors.SyntaxError):  # one statement at a time
            fetch(sql)


def test_the_identity_and_role_are_set_and_do_not_survive():
    with reader(**EMPLOYEE) as con:
        row = con.execute(
            "SELECT current_user, current_setting('app.employee_id'), current_setting('app.role'), "
            "current_setting('statement_timeout'), current_setting('transaction_read_only')"
        ).fetchone()
        assert row == ("chatbot_ro", "35", "employee", "3s", "on")
    with pool("query_staff").connection() as con:
        assert con.execute("SELECT current_user, coalesce(current_setting('app.employee_id', true), '')").fetchone() == (
            "mnt_query_staff",
            "",
        )


def test_the_api_role_reads_no_hr_table_by_itself():
    with pool("app").connection() as con, pytest.raises(DENIED):
        con.execute("SELECT 1 FROM public.employees")


@pytest.mark.parametrize("table", ["employee_private", "app_config"])
def test_restricted_tables(table):
    with pytest.raises(DENIED):
        fetch(f"SELECT * FROM {table}", HR)


@pytest.mark.parametrize("table", PERSONAL)
def test_row_level_security(table):
    assert {r[0] for r in fetch(f"SELECT DISTINCT employee_id FROM {table}")} <= {35}
    with pool("query_staff").connection() as con, con.transaction(force_rollback=True):
        con.execute("SET LOCAL ROLE chatbot_ro")  # no identity: nothing
        assert con.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
