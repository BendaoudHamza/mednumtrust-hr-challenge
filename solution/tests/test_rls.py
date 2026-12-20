"""Row-level security per role (db/access/010_row_level_security.sql), table by table, from Yassir's spec.

Run as the API runs the generated SQL: the query login of the role (mnt_query_staff or mnt_query_hr) sets the identity,
then takes its chatbot role (chatbot_ro or chatbot_hr).
The hierarchy used below is read from the data, not written down: the tests follow a reload of the HRIS.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""

import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.database import pool, reader  # noqa: E402
from live_data import ADMIN  # noqa: E402

try:
    with pool("query_staff").connection(), pool("query_hr").connection():
        pass
    admin = psycopg.connect(ADMIN, autocommit=True)
except Exception:
    pytest.skip("no database", allow_module_level=True)

DENIED = psycopg.errors.InsufficientPrivilege
OPEN = ("sites", "departments", "job_positions", "salary_grid", "leave_types", "trainings", "job_postings", "employees")
CHAIN = ("leave_requests", "leave_balances", "training_enrollments", "performance_reviews")
ALL = OPEN + CHAIN + ("salaries", "applications")


def q(sql, *args):
    return admin.execute(sql, args).fetchall()


def chain_of(manager):
    return {
        r[0]
        for r in q(
            """WITH RECURSIVE c AS (SELECT employee_id FROM employees WHERE manager_id = %s
                               UNION SELECT e.employee_id FROM employees e JOIN c ON e.manager_id = c.employee_id)
                               SELECT employee_id FROM c""",
            manager,
        )
    } - {manager}


EMPLOYEE = 35
# A manager whose chain goes deeper than the direct reports, to test "whole reporting chain".
# Not the top of the company: someone must stay outside the chain.
DEEP = q("""SELECT m.manager_id FROM employees m JOIN employees e ON e.manager_id = m.employee_id
            JOIN employees boss ON boss.employee_id = m.manager_id
            WHERE boss.manager_id IS NOT NULL GROUP BY m.manager_id ORDER BY count(*) DESC LIMIT 1""")[0][0]
DIRECT = {r[0] for r in q("SELECT employee_id FROM employees WHERE manager_id = %s", DEEP)}
HR = q("SELECT employee_id FROM employees ORDER BY employee_id LIMIT 1")[0][0]


def ids(sql, who, role):
    with reader(who, role) as con:
        return {r[0] for r in con.execute(sql)}


def count(table, who, role):
    with reader(who, role) as con:
        return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def total(table):
    return q(f"SELECT count(*) FROM {table}")[0][0]


# ------------------------------------------------------------------------------------------- per role, per table
@pytest.mark.parametrize("table", OPEN)
@pytest.mark.parametrize("role", ["employee", "manager", "hr_admin"])
def test_reference_tables_and_directory_are_open_to_every_role(table, role):
    assert count(table, EMPLOYEE, role) == total(table)


@pytest.mark.parametrize("table", ALL)
def test_hr_reads_every_row(table):
    assert count(table, HR, "hr_admin") == total(table)


@pytest.mark.parametrize("role", ["employee", "manager"])
def test_salaries_own_rows_only_even_for_a_manager(role):
    who = DEEP if role == "manager" else EMPLOYEE
    assert ids("SELECT employee_id FROM salaries", who, role) == {who}


@pytest.mark.parametrize("table", CHAIN)
def test_employee_sees_own_rows(table):
    assert ids(f"SELECT employee_id FROM {table}", EMPLOYEE, "employee") <= {EMPLOYEE}


@pytest.mark.parametrize("table", CHAIN)
def test_manager_sees_own_rows_and_the_whole_chain(table):
    seen = ids(f"SELECT employee_id FROM {table}", DEEP, "manager")
    expected = {r[0] for r in q(f"SELECT employee_id FROM {table} WHERE employee_id = ANY(%s)", list(chain_of(DEEP) | {DEEP}))}
    assert seen == expected and seen - DIRECT - {DEEP}, "indirect reports must be there too"


@pytest.mark.parametrize("table", CHAIN)
def test_the_same_person_as_employee_sees_no_team(table):
    assert ids(f"SELECT employee_id FROM {table}", DEEP, "employee") <= {DEEP}


@pytest.mark.parametrize("role", ["employee", "manager"])
def test_applications_are_closed_outside_hr(role):
    with pytest.raises(DENIED):
        count("applications", DEEP, role)


@pytest.mark.parametrize("column", ["status", "termination_reason", "birth_date"])
@pytest.mark.parametrize("role", ["employee", "manager"])
def test_hr_columns_of_employees(column, role):
    with pytest.raises(DENIED):
        count(f"(SELECT {column} FROM employees) t", EMPLOYEE, role)
    assert count(f"(SELECT {column} FROM employees) t", HR, "hr_admin") == total("employees")


@pytest.mark.parametrize("table", ["employee_private", "app_config"])
@pytest.mark.parametrize("role", ["employee", "manager", "hr_admin"])
def test_restricted_tables_for_every_role(table, role):
    with pytest.raises(DENIED):
        count(table, HR, role)


# ------------------------------------------------------------------------------------------- identity
@contextmanager
def raw(db_role, settings):
    """The settings written as they are, even malformed: what an attacker would try."""
    login = "query_hr" if db_role == "chatbot_hr" else "query_staff"
    with pool(login).connection() as con, con.transaction(force_rollback=True):
        for key, value in settings.items():
            con.execute("SELECT set_config(%s, %s, true)", (key, value))
        con.execute(f"SET LOCAL ROLE {db_role}")
        yield con


@pytest.mark.parametrize(
    "settings",
    [
        {},
        {"app.employee_id": "", "app.role": ""},
        {"app.employee_id": "35"},
        {"app.role": "employee"},
        {"app.employee_id": "35", "app.role": "admin"},
        {"app.employee_id": "35", "app.role": "HR_ADMIN"},
        {"app.employee_id": "35 OR 1=1", "app.role": "employee"},
        {"app.employee_id": "-1", "app.role": "manager"},
        {"app.employee_id": "99999999999", "app.role": "employee"},
    ],
)
@pytest.mark.parametrize("db_role", ["chatbot_ro", "chatbot_hr"])
def test_missing_empty_or_fake_identity_gives_no_rows(settings, db_role):
    with raw(db_role, settings) as con:
        for table in ("employees", "salaries", "leave_requests", "sites"):
            assert con.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,), (table, settings)


@pytest.mark.parametrize("db_role,role", [("chatbot_ro", "hr_admin"), ("chatbot_hr", "employee"), ("chatbot_hr", "manager")])
def test_a_role_setting_that_does_not_match_the_database_role_gives_nothing(db_role, role):
    with raw(db_role, {"app.employee_id": str(HR), "app.role": role}) as con:
        assert con.execute("SELECT count(*) FROM salaries").fetchone() == (0,)
        assert con.execute("SELECT count(*) FROM employees").fetchone() == (0,)


def test_identity_does_not_survive_the_transaction_on_a_pooled_connection():
    with pool("query_hr").connection() as con:
        with con.transaction():
            con.execute("SELECT set_config('app.employee_id', %s, true), set_config('app.role', 'hr_admin', true)", (str(HR),))
            con.execute("SET LOCAL ROLE chatbot_hr")
            assert con.execute("SELECT count(*) FROM salaries").fetchone()[0] == total("salaries")
        # COMMIT done: same connection, settings read '' and the login role is back.
        assert con.execute("SELECT current_user, current_setting('app.role', true)").fetchone() == ("mnt_query_hr", "")
        with con.transaction(force_rollback=True):
            con.execute("SET LOCAL ROLE chatbot_hr")
            assert con.execute("SELECT count(*) FROM salaries").fetchone() == (0,)


@pytest.mark.parametrize("db_role", ["chatbot_ro", "chatbot_hr"])
def test_set_config_refused_to_both_chatbot_roles(db_role):
    with raw(db_role, {"app.employee_id": "35", "app.role": "employee"}) as con, pytest.raises(DENIED):
        con.execute("SELECT set_config('app.role', 'hr_admin', true)")


@pytest.mark.parametrize("role", ["employee", "hr_admin"])
def test_read_only_and_timeout_still_active_after_set_local_role(role):
    with reader(EMPLOYEE if role == "employee" else HR, role, timeout="1s") as con:
        assert con.execute("SELECT current_setting('transaction_read_only'), current_setting('statement_timeout')").fetchone() == (
            "on",
            "1s",
        )
        with pytest.raises(psycopg.errors.QueryCanceled):
            con.execute("SELECT pg_sleep(3)")
    with reader(HR, "hr_admin") as con, pytest.raises((psycopg.errors.ReadOnlySqlTransaction, DENIED)):
        con.execute("DELETE FROM sites")


def test_the_chatbot_roles_cannot_switch_with_set_config():
    for start, target in (("chatbot_ro", "chatbot_hr"), ("chatbot_hr", "chatbot_ro"), ("chatbot_ro", "mnt_api")):
        with raw(start, {"app.employee_id": "35", "app.role": "employee"}) as con, pytest.raises(DENIED):
            con.execute(f"SELECT set_config('role', '{target}', true)")


@pytest.mark.parametrize(
    "sql", ["SET ROLE chatbot_hr", "RESET ROLE", "SET LOCAL app.role = 'hr_admin'", "SET app.employee_id = '13'", "SHOW ALL", "VALUES (1)"]
)
def test_statements_that_are_not_queries_never_run(sql):
    """Postgres checks SET ROLE against the login (mnt_api), and anyone may SET a custom setting: only the
    validator and execution.run stand in the way, so execution.run refuses on its own."""
    from nl2sql import execution

    with pytest.raises(execution.AccessDenied):
        execution.run(sql, {"employee_id": EMPLOYEE, "role": "employee"})


# ------------------------------------------------------------------------------------------- is_in_my_reports
def test_is_in_my_reports_follows_the_whole_chain_and_excludes_self():
    indirect = next(iter(chain_of(DEEP) - DIRECT))
    outsider = q("SELECT employee_id FROM employees WHERE employee_id <> ALL(%s) LIMIT 1", list(chain_of(DEEP) | {DEEP}))[0][0]
    with reader(DEEP, "manager") as con:
        got = con.execute(
            "SELECT is_in_my_reports(%s), is_in_my_reports(%s), is_in_my_reports(%s), is_in_my_reports(%s), is_in_my_reports(NULL)",
            (next(iter(DIRECT)), indirect, DEEP, outsider),
        ).fetchone()
    assert got == (True, True, False, False, False)


def test_is_in_my_reports_stops_on_a_cycle():
    """A loop in manager_id (bad data) must not hang. Made in a transaction that is rolled back."""
    a, b = sorted(DIRECT)[:2]
    with psycopg.connect(ADMIN) as con, con.transaction(force_rollback=True):
        con.execute("UPDATE employees SET manager_id = %s WHERE employee_id = %s", (b, a))
        con.execute("UPDATE employees SET manager_id = %s WHERE employee_id = %s", (a, b))
        con.execute("SELECT set_config('app.employee_id', %s, true), set_config('app.role', 'manager', true)", (str(a),))
        con.execute("SET LOCAL statement_timeout = '2s'")
        con.execute("SET LOCAL ROLE chatbot_ro")
        assert con.execute("SELECT is_in_my_reports(%s), is_in_my_reports(%s)", (b, a)).fetchone() == (True, False)


def test_is_in_my_reports_is_not_open_to_everyone():
    grantees = {
        r[0]
        for r in q("""SELECT grantee FROM information_schema.routine_privileges
                                   WHERE routine_name = 'is_in_my_reports' AND privilege_type = 'EXECUTE'""")
    }
    assert grantees <= {"chatbot_ro", "chatbot_hr", "postgres"} and "PUBLIC" not in grantees
    definer, path = q("""SELECT prosecdef, proconfig FROM pg_proc WHERE proname = 'is_in_my_reports'""")[0]
    assert definer and path == ["search_path=pg_catalog"]


# ------------------------------------------------------------------------------------------- aggregates
def managers_with(n):
    return [
        r[0]
        for r in q(
            """SELECT manager_id FROM employees WHERE termination_date IS NULL
                               AND contract_type IN ('CDI', 'CDD') AND manager_id IS NOT NULL
                               GROUP BY manager_id HAVING count(*) = %s""",
            n,
        )
    ]


@pytest.mark.parametrize("size,shown", [(4, False), (5, True)])
def test_team_salary_needs_5_direct_reports(size, shown):
    manager = managers_with(size)[0]
    with reader(manager, "manager") as con:
        rows = con.execute("SELECT headcount, avg_base_salary FROM v_my_team_salary").fetchall()
    assert bool(rows) == shown
    if shown:
        assert rows[0][0] == size


def test_team_salary_is_the_direct_team_only_and_not_for_employees():
    with reader(DEEP, "manager") as con:
        headcount = con.execute("SELECT headcount FROM v_my_team_salary").fetchone()[0]
    direct = q(
        """SELECT count(*) FROM employees WHERE manager_id = %s AND termination_date IS NULL
                  AND contract_type IN ('CDI', 'CDD')""",
        DEEP,
    )[0][0]
    assert headcount == direct
    with reader(DEEP, "employee") as con:
        assert con.execute("SELECT * FROM v_my_team_salary").fetchall() == []
    with raw("chatbot_ro", {"app.employee_id": str(DEEP)}) as con:
        assert con.execute("SELECT * FROM v_my_team_salary").fetchall() == []


@pytest.mark.parametrize("view,key", [("v_age_by_department", "department"), ("v_age_by_site", "site")])
def test_age_views_hide_small_groups_and_one_more(view, key):
    with reader(EMPLOYEE, "employee") as con:
        rows = con.execute(f"SELECT {key}, headcount, avg_age FROM {view}").fetchall()
    hidden = [r for r in rows if r[2] is None]
    assert all(r[1] >= 5 for r in rows if r[2] is not None)
    small = [r for r in rows if r[1] < 5]
    assert all(r in hidden for r in small)
    # Never exactly one hidden group, and never fewer than 5 people hidden in all: subtracting the shown groups from a
    # total gives only the average of 5 people or more (finding 6).
    assert len(hidden) != 1
    assert not hidden or sum(r[1] for r in hidden) >= 5
    if len(small) == 1:
        smallest_shown_size = min(r[1] for r in rows if r[1] >= 5)
        assert any(r[1] == smallest_shown_size for r in hidden)


def test_age_views_cannot_be_combined_to_isolate_a_hidden_group():
    """Total age from the site view minus the shown departments: only the sum of 2 or more hidden groups."""
    with reader(EMPLOYEE, "employee") as con:
        departments = con.execute("SELECT headcount, avg_age FROM v_age_by_department").fetchall()
        sites = con.execute("SELECT headcount, avg_age FROM v_age_by_site").fetchall()
    if any(a is None for _, a in sites):
        pytest.skip("a site is hidden too")
    hidden = [h for h, a in departments if a is None]
    assert len(hidden) == 0 or (len(hidden) >= 2 and sum(hidden) >= 5)


def test_age_views_need_a_valid_role():
    with raw("chatbot_ro", {"app.employee_id": "35", "app.role": "nobody"}) as con:
        assert con.execute("SELECT count(*) FROM v_age_by_department").fetchone() == (0,)


@pytest.mark.parametrize("view", ["v_my_team_salary", "v_age_by_department", "v_age_by_site"])
def test_views_are_security_barrier(view):
    options = q("SELECT reloptions FROM pg_class WHERE relname = %s", view)[0][0]
    assert "security_barrier=true" in options


def test_no_policy_left_from_the_temporary_version():
    assert q("SELECT tablename FROM pg_policies WHERE policyname = 'tmp_self_only'") == []
    forced = {
        r[0]
        for r in q("""SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace
                                 AND relrowsecurity AND relforcerowsecurity""")
    }
    assert set(ALL) <= forced


AGE = "ROUND(AVG((DATE '2026-12-01' - birth_date) / 365.25), 1)"
# Two averages on groups that differ by one person: n*a1 - (n-1)*a2 is that person's age (finding 1).
DIFFERENCE_ATTACK = [
    f"SELECT {AGE}, COUNT(*) FROM employees WHERE termination_date IS NULL",
    f"SELECT {AGE}, COUNT(*) FROM employees WHERE termination_date IS NULL AND employee_id <> {EMPLOYEE}",
    f"SELECT {AGE} FROM employees WHERE department_id = (SELECT department_id FROM employees WHERE employee_id = {EMPLOYEE})",
    "SELECT COUNT(*) FILTER (WHERE birth_date < DATE '1980-01-01') FROM employees",
    "SELECT COUNT(*) FROM employees WHERE birth_date BETWEEN DATE '1980-01-01' AND DATE '1980-01-31'",
]


@pytest.mark.parametrize("role", ["employee", "manager"])
@pytest.mark.parametrize("sql", DIFFERENCE_ATTACK)
def test_birth_dates_closed_outside_hr_so_no_difference_of_averages(sql, role):
    from nl2sql import execution

    who = EMPLOYEE if role == "employee" else DEEP
    with reader(who, role) as con, pytest.raises(DENIED):  # the database itself
        con.execute(sql)
    with pytest.raises(execution.AccessDenied):  # and the executor, before it
        execution.run(sql, {"employee_id": who, "role": role})


def test_birth_date_aggregates_still_open_to_hr():
    from nl2sql import execution

    first, second = (execution.run(s, {"employee_id": HR, "role": "hr_admin"}).rows[0] for s in DIFFERENCE_ATTACK[:2])
    assert first[0] > 18 and first[1] == second[1] + 1


# ------------------------------------------------------------------------------------------- chatbot_hr
@pytest.mark.parametrize("role", ["employee", "manager"])
def test_employee_and_manager_never_reach_chatbot_hr(role):
    from nl2sql import execution

    user = {"employee_id": DEEP, "role": role}
    with reader(**user) as con:
        assert con.execute("SELECT current_user").fetchone() == ("chatbot_ro",)
        assert con.execute("SELECT pg_has_role('chatbot_ro', 'chatbot_hr', 'MEMBER')").fetchone() == (False,)
        with pytest.raises(DENIED):
            con.execute("SELECT set_config('role', 'chatbot_hr', true)")
    for sql in ("SET ROLE chatbot_hr", "SET LOCAL ROLE chatbot_hr", "SET app.role = 'hr_admin'"):
        with pytest.raises(execution.AccessDenied):
            execution.run(sql, user)
    # Whatever the generated SQL says, the rows stay the staff rows.
    assert execution.run("SELECT COUNT(DISTINCT employee_id) FROM salaries WHERE employee_id = :current_employee_id", user).rows == [[1]]


@pytest.mark.parametrize("role", ["HR_ADMIN", "hr_admin ", "admin", "", None])
def test_reader_refuses_any_role_but_the_three(role):
    with pytest.raises(ValueError), reader(EMPLOYEE, role):
        pass


def test_hr_role_is_taken_only_from_the_authenticated_user():
    with reader(HR, "hr_admin") as con:
        assert con.execute("SELECT current_user").fetchone() == ("chatbot_hr",)
    from api import contract

    with pytest.raises(ValidationError):
        contract.User(employee_id=EMPLOYEE, role="superuser")


@pytest.mark.parametrize("table", ["employee_private", "app_config"])
def test_chatbot_hr_cannot_read_restricted_tables(table):
    assert q(f"SELECT has_any_column_privilege('chatbot_hr', 'public.{table}', 'SELECT')") == [(False,)]
    with reader(HR, "hr_admin") as con, pytest.raises(DENIED):
        con.execute(f"SELECT * FROM {table}")


def test_chatbot_hr_reads_nothing_in_app_and_writes_nothing():
    assert (
        q("""SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'app'::regnamespace
                AND has_any_column_privilege('chatbot_hr', c.oid, 'SELECT')""")
        == []
    )
    assert (
        q("""SELECT c.relname FROM pg_class c WHERE c.relnamespace IN ('public'::regnamespace, 'app'::regnamespace)
                AND c.relkind IN ('r', 'v', 'p')
                AND has_table_privilege('chatbot_hr', c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')""")
        == []
    )
    readable = {
        r[0]
        for r in q("""SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace
                                   AND c.relkind IN ('r', 'p') AND has_any_column_privilege('chatbot_hr', c.oid, 'SELECT')""")
    }
    assert readable == set(ALL)
    assert q("SELECT has_function_privilege('chatbot_hr', 'pg_catalog.set_config(text, text, boolean)', 'EXECUTE')") == [(False,)]


def test_only_the_api_login_can_take_a_chatbot_role():
    members = q("""SELECT g.rolname, r.rolname, m.inherit_option FROM pg_auth_members m
                   JOIN pg_roles g ON g.oid = m.roleid JOIN pg_roles r ON r.oid = m.member
                   WHERE g.rolname IN ('chatbot_ro', 'chatbot_hr')""")
    assert {(g, r) for g, r, _ in members} == {("chatbot_ro", "mnt_query_staff"), ("chatbot_hr", "mnt_query_hr")}
    assert not any(inherit for *_, inherit in members)
    assert q("SELECT rolcanlogin, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'chatbot_hr'") == [(False, False, False)]


# ------------------------------------------------------------------------------------------- logins (findings 2, 3)
@pytest.mark.parametrize("login,other", [("query_staff", "chatbot_hr"), ("query_hr", "chatbot_ro")])
def test_a_query_login_cannot_become_the_other_chatbot_role(login, other):
    with pool(login).connection() as con, con.transaction(force_rollback=True), pytest.raises(DENIED):
        con.execute(f"SET LOCAL ROLE {other}")


@pytest.mark.parametrize("role", ["employee", "manager"])
def test_from_chatbot_ro_set_role_chatbot_hr_is_refused(role):
    """What Yassir did: SET ROLE from inside the staff transaction. Postgres checks the login, which is not a member."""
    with reader(DEEP, role) as con, pytest.raises(DENIED):
        con.execute("SET LOCAL ROLE chatbot_hr")


@pytest.mark.parametrize("chatbot", ["chatbot_ro", "chatbot_hr"])
def test_the_app_login_cannot_take_a_chatbot_role(chatbot):
    from core.database import pool as pools

    with pools("app").connection() as con, pytest.raises(DENIED):
        con.execute(f"SET LOCAL ROLE {chatbot}")


def test_chatbot_roles_cannot_log_in_and_have_no_password():
    assert q("""SELECT rolname, rolcanlogin, rolpassword IS NULL FROM pg_authid
                WHERE rolname IN ('chatbot_ro', 'chatbot_hr') ORDER BY 1""") == [("chatbot_hr", False, True), ("chatbot_ro", False, True)]


def test_the_startup_check_of_the_logins_passes():
    from core import database

    assert database.check_logins() == []


def test_the_pool_comes_from_the_authenticated_role():
    from core import database

    assert database.query_pool("hr_admin") == "query_hr"
    assert {database.query_pool(r) for r in ("employee", "manager")} == {"query_staff"}


# ------------------------------------------------------------------------------------------- side effects (finding 5)
SIDE_EFFECTS = [
    "SELECT pg_logical_emit_message(false, 'mnt', 'x')",
    "SELECT pg_notify('mnt', 'x')",
    "SELECT pg_advisory_lock(1)",
    "SELECT pg_try_advisory_lock(1, 2)",
    "SELECT pg_advisory_xact_lock(1)",
    "SELECT pg_cancel_backend(pg_backend_pid())",
    "SELECT pg_terminate_backend(1, 0)",
]


@pytest.mark.parametrize("role", ["employee", "hr_admin"])
@pytest.mark.parametrize("sql", SIDE_EFFECTS)
def test_functions_with_side_effects_are_closed(sql, role):
    with reader(EMPLOYEE if role == "employee" else HR, role) as con, pytest.raises(DENIED):
        con.execute(sql)


# ------------------------------------------------------------------------------------------- start check, exact lists
@pytest.mark.parametrize(
    "planted,expected",
    [
        ("CREATE TABLE access.salaries_copy AS SELECT * FROM public.salaries", "relation access.salaries_copy"),
        ("GRANT pg_read_all_data TO chatbot_ro", "chatbot_ro is a member of pg_read_all_data"),
        ("GRANT pg_read_all_data TO mnt_query_staff", "mnt_query_staff is a member of pg_read_all_data"),
        ("GRANT pg_read_all_data TO mnt_dashboard", "mnt_dashboard is a member of pg_read_all_data"),
        (
            "CREATE POLICY extra ON public.salaries AS PERMISSIVE FOR SELECT TO chatbot_ro USING (true)",
            "unexpected policy extra on salaries for chatbot_ro",
        ),
        ("DROP POLICY staff_own ON public.salaries", "missing policy staff_own on salaries for chatbot_ro"),
        (
            "CREATE FUNCTION public.is_in_my_reports(target_id bigint) RETURNS boolean LANGUAGE sql SECURITY DEFINER AS 'SELECT true'",
            "SECURITY DEFINER function public.is_in_my_reports(bigint) is not on the list",
        ),
        (
            "CREATE SCHEMA shadow; CREATE VIEW shadow.v_age_by_site AS SELECT 1 AS x; "
            "GRANT USAGE ON SCHEMA shadow TO chatbot_ro; GRANT SELECT ON shadow.v_age_by_site TO chatbot_ro",
            "chatbot_ro can read the view shadow.v_age_by_site",
        ),
        (
            "CREATE OR REPLACE VIEW public.v_age_by_site WITH (security_barrier) AS "
            "SELECT s.name AS site, count(*)::int AS headcount, avg(x.base_salary)::numeric AS avg_age "
            "FROM public.sites s JOIN public.employees e ON e.site_id = s.site_id "
            "JOIN public.salaries x ON x.employee_id = e.employee_id GROUP BY s.name",
            "the view public.v_age_by_site reads",
        ),
        (
            "GRANT EXECUTE ON FUNCTION pg_catalog.pg_advisory_xact_lock_shared(bigint) TO chatbot_ro",
            "chatbot_ro can call pg_advisory_xact_lock_shared(bigint)",
        ),
        (
            "GRANT EXECUTE ON FUNCTION pg_catalog.pg_try_advisory_xact_lock(integer, integer) TO PUBLIC",
            "chatbot_hr can call pg_try_advisory_xact_lock(integer,integer)",
        ),
    ],
)
def test_the_start_check_catches_a_planted_mistake(planted, expected):
    """Each mistake of Yassir's second RLS review (findings 2 and 3), planted in a transaction that is rolled back."""
    from db import migrate

    with psycopg.connect(ADMIN) as con:
        with con.cursor() as cur:
            before = migrate.check_exact(cur)
        with con.transaction(force_rollback=True), con.cursor() as cur:
            cur.execute(planted)
            try:
                migrate.check_closed(cur)
                problems = ""
            except SystemExit as stop:
                problems = str(stop)
    clean = before == []
    caught = expected in problems
    assert clean and caught
