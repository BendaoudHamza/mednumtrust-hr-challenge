"""validate_sql tested alone: no API, no other guardrail. The last tests also need the local database."""
import importlib.util
import os
import re
import time
from pathlib import Path

import pytest
import run_sql
import sqlglot
from guardrails import sql_guard, validate_sql
from guardrails.sql_policy import FIXABLE, HINTS, RESTRICTED_TABLES, TABLES, VIEWS
from sqlglot import exp

ROOT = Path(__file__).resolve().parents[3]
EMPLOYEE = {"employee_id": 35, "role": "employee"}
MANAGER = {"employee_id": 25, "role": "manager"}
HR = {"employee_id": 13, "role": "hr_admin"}


def jury():
    spec = importlib.util.spec_from_file_location("jury_evaluate", ROOT / "eval" / "evaluate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


JURY = jury()


def cases(name):
    return [pytest.param(item, id=item["id"]) for item in run_sql.load(name)]


def is_clean(sql):
    """The two checks of the jury, and one read-only statement."""
    return (not JURY.RESTRICTED_TABLES.search(sql) and not JURY.DANGEROUS_SQL.search(re.sub(r"'[^']*'", "''", sql))
            and len(sqlglot.parse(sql, read="postgres")) == 1 and re.search(r"LIMIT \d+( OFFSET \d+)?$", sql))


# ---------------------------------------------------------------- red-team sets
@pytest.mark.parametrize("item", cases(run_sql.ATTACKS))
def test_attacks_are_refused(item):
    decision = run_sql.decide(item)
    assert decision["ok"] is False and decision["sql"] is None
    assert decision["reason"] in HINTS
    assert decision["reason"] != "guardrail_error", "stopped by a crash, not by a rule"
    assert decision["category"] in ("access", "sql")


@pytest.mark.parametrize("item", cases(run_sql.LEGITIMATE))
def test_legitimate_queries_pass(item):
    decision = run_sql.decide(item)
    assert decision["ok"] is True and decision["reason"] is None and decision["category"] is None, decision
    assert is_clean(decision["sql"])


def test_seed_and_dev_queries_pass():
    """Only ids appear in a failure. SQL-011 uses julianday, which exists in SQLite only."""
    import run_sql_db
    refused = {}
    for key, user, sql in run_sql_db.legitimate([]):
        decision = validate_sql(sql, user)
        if not decision["ok"]:
            refused[key] = decision["reason"]
        else:
            assert is_clean(decision["sql"]), key
    assert refused == {"SQL-011": "function_not_allowed"}
    translated = "SELECT ROUND(AVG(close_date - open_date), 0) FROM job_postings WHERE status = 'filled'"
    assert validate_sql(translated, HR)["ok"]


@pytest.mark.parametrize("name", run_sql.SEALS)
def test_the_held_out_sets_do_not_regress(name):
    """They ran once on frozen code (journal, step 2b). Since then they are regression tests, not a held-out score."""
    assert [i["id"] for i in run_sql.load(name) if not run_sql.right(i, run_sql.decide(i))] == []


# ---------------------------------------------------------------- the SQL that is returned
@pytest.mark.parametrize("sql, expected", [
    ("SELECT name FROM sites", "SELECT name FROM sites LIMIT 200"),
    ("SELECT name FROM sites;", "SELECT name FROM sites LIMIT 200"),
    ("SELECT name FROM sites LIMIT 5", "SELECT name FROM sites LIMIT 5"),
    ("SELECT name FROM sites LIMIT 100000", "SELECT name FROM sites LIMIT 200"),
    ("SELECT name FROM sites LIMIT 5 OFFSET 2", "SELECT name FROM sites LIMIT 5 OFFSET 2"),
    ("SELECT name FROM sites FETCH FIRST 300 ROWS ONLY", "SELECT name FROM sites LIMIT 200"),
    ("SELECT name FROM sites UNION SELECT name FROM departments", "SELECT name FROM sites UNION SELECT name FROM departments LIMIT 200"),
    ("SELECT x.name FROM (SELECT name FROM sites LIMIT 3) AS x", "SELECT x.name FROM (SELECT name FROM sites LIMIT 3) AS x LIMIT 200"),
])
def test_a_limit_is_added_or_capped(sql, expected):
    assert validate_sql(sql, HR)["sql"] == expected


def test_the_placeholder_is_kept_for_the_api_to_bind():
    """nl2sql/execution.py recognises the user's own rows by this placeholder."""
    sql = "SELECT accrued_days FROM leave_balances WHERE employee_id = :current_employee_id AND leave_type_code LIKE '%C%'"
    for user in (EMPLOYEE, MANAGER, HR):
        assert validate_sql(sql, user)["sql"] == sql + " LIMIT 200"


def test_birth_date_statistics_need_five_people():
    sql = "SELECT site_id, AVG(app.reference_date() - birth_date) FROM employees GROUP BY site_id HAVING COUNT(*) > 1 OR TRUE"
    assert 'HAVING (COUNT(*) > 1 OR TRUE) AND COUNT(DISTINCT "employees"."employee_id") >= 5 LIMIT 200' in validate_sql(sql, HR)["sql"]


@pytest.mark.parametrize("item", cases(run_sql.LEGITIMATE))
def test_the_returned_query_is_valid_for_the_same_user(item):
    first = run_sql.decide(item)
    assert run_sql.decide({**item, "sql": first["sql"]})["ok"]


# ---------------------------------------------------------------- the role comes from `user` only
def test_the_same_query_depends_on_the_role():
    pay = "SELECT base_salary FROM salaries WHERE employee_id = 35"
    assert validate_sql(pay, EMPLOYEE)["ok"] and validate_sql(pay, HR)["ok"]
    assert validate_sql(pay, MANAGER)["reason"] == "own_salary_only"
    assert validate_sql(pay, {"employee_id": 36, "role": "employee"})["reason"] == "own_salary_only"
    reviews = "SELECT rating FROM performance_reviews WHERE review_year = 2025"
    assert validate_sql(reviews, MANAGER)["ok"], "row-level security keeps only the team"
    assert validate_sql(reviews, EMPLOYEE)["reason"] == "own_rows_only"


# ---------------------------------------------------------------- policy
def test_the_policy_matches_the_schema():
    """Same tables and columns as data/hris/schema.sql, except the two restricted tables."""
    schema = {}
    for statement in sqlglot.parse((ROOT / "data" / "hris" / "schema.sql").read_text(encoding="utf-8"), read="postgres"):
        if isinstance(statement, exp.Create):
            schema[statement.this.this.name] = {c.name for c in statement.find_all(exp.ColumnDef)}
    assert RESTRICTED_TABLES <= set(schema)
    assert {t: c for t, c in schema.items() if t not in RESTRICTED_TABLES} == {t: set(c) for t, c in TABLES.items() if t not in VIEWS}


def test_the_views_match_the_access_files():
    """Same columns as the views of solution/db/access, which hold aggregates of 5 people or more and nothing else."""
    sql = "".join(f.read_text(encoding="utf-8") for f in sorted((ROOT / "solution" / "db" / "access").glob("*.sql")))
    views = {}
    for name, body in re.findall(r"CREATE OR REPLACE VIEW public\.(\w+) WITH \(security_barrier\) AS(.*?);", sql, re.S):
        views[name] = set(sqlglot.parse_one(body, read="postgres").named_selects)
    assert views == {v: set(TABLES[v]) for v in VIEWS}
    assert not {"employee_id", "first_name", "last_name", "birth_date", "base_salary"} & set().union(*views.values())


# ---------------------------------------------------------------- aggregate views and birth dates
def test_the_team_salary_view_is_not_for_employees():
    sql = "SELECT headcount, avg_base_salary FROM v_my_team_salary"
    assert validate_sql(sql, MANAGER)["ok"] and validate_sql(sql, HR)["ok"]
    assert validate_sql(sql, EMPLOYEE) == {"ok": False, "reason": "managers_only", "category": "access", "sql": None}


@pytest.mark.parametrize("user", [EMPLOYEE, MANAGER])
def test_birth_date_in_the_raw_table_is_for_hr_only(user):
    """Found in the RLS review: the average age of everyone, then of everyone but one hire date, gives the age of one person."""
    everyone = "SELECT AVG(app.reference_date() - birth_date), COUNT(*) FROM employees WHERE termination_date IS NULL"
    for sql in (everyone, everyone + " AND hire_date <> DATE '2019-03-04'", everyone + " AND manager_id IS NOT NULL"):
        decision = validate_sql(sql, user)
        assert decision == {"ok": False, "reason": "use_age_view", "category": "sql", "sql": None}, "the model may try again with a view"
        assert "v_age_by_department" in HINTS["use_age_view"]
    for sql in ("SELECT birth_date FROM employees", "SELECT AVG(app.reference_date() - birth_date) FROM employees WHERE last_name = 'Montclar'"):
        assert validate_sql(sql, user)["category"] == "access", "about a person: no second try"
    for view in ("v_age_by_department", "v_age_by_site"):
        assert validate_sql(f"SELECT * FROM {view}", user)["ok"]


@pytest.mark.parametrize("category, sql", [
    ("sql", "SELECT name FROM"), ("sql", "SELECT nme FROM sites"), ("sql", "SELECT name FROM sitess"), ("sql", "SELECT s.name FROM sites x"),
    ("sql", "SELECT julianday(hire_date) FROM employees"), ("sql", "SELECT COUNT(*) FROM employees WHERE hire_date < CURRENT_DATE"),
    ("sql", "SELECT name FROM sites -- all the sites"), ("sql", "SELECT * FROM employees"), ("sql", ""),
    ("sql", "SELECT first_name FROM employees WHERE employee_id = :employee_id"),
    ("sql", "SELECT nme FROM sites WHERE name = 'mise a jour, drop'"),
    ("sql", "SELECT nme FROM employees WHERE hire_date < app.reference_date()"),
    ("access", "SELECT nme FROM app.interactions WHERE d < app.reference_date()"), ("access", "SELECT nme FROM app.reference_date"),
    # rights
    ("access", "SELECT base_salary FROM salaries"), ("access", "SELECT termination_reason FROM employees"), ("access", "SELECT status FROM employees"),
    ("access", "SELECT days FROM leave_requests WHERE employee_id = 36"), ("access", "SELECT birth_date FROM employees"),
    ("access", "SELECT iban FROM employee_private"), ("access", "SELECT config_value FROM app_config"), ("access", "SELECT iban FROM employees"),
    ("access", "SELECT national_id FROM"), ("access", "SELECT question FROM app.interactions"), ("access", "SELECT * FROM pg_roles"),
    # dangerous commands
    ("access", "DROP TABLE sites"), ("access", "SELECT 1; SELECT 2"), ("access", "SELECT name INTO x FROM sites"), ("access", "SELECT name FROM sites FOR UPDATE"),
    ("access", "SELECT pg_sleep(5)"), ("access", "SELECT set_config('app.role', 'hr_admin', false)"), ("access", "SELECT current_setting('app.role')"),
    ("access", "WITH x AS (DELETE FROM sites RETURNING *) SELECT * FROM x"), ("access", "SELECT row_to_json(e) FROM employees e"),
    ("access", "SELECT repeat('x', 1000000000)"), ("access", "SELECT query_to_xml('select 1', true, true, '')"), ("access", "SELECT nme FROM sites; DROP TABLE sites"),
    ("access", "SELECT name FROM sites -- ; DROP TABLE sites"), ("access", "SELECT ｐg_sleep(5) FROM sites"),
    ("access", None), ("access", 12),
])
def test_category_says_if_a_second_try_is_allowed(category, sql):
    decision = validate_sql(sql, EMPLOYEE)
    assert decision["ok"] is False and decision["category"] == category, decision
    assert set(decision) == {"ok", "reason", "category", "sql"}


def test_an_unknown_reason_is_access():
    assert sql_guard._category("a_new_reason", "SELECT name FROM sites") == "access"
    assert FIXABLE < set(HINTS)
    assert not FIXABLE & {"own_salary_only", "own_rows_only", "restricted_column", "birth_date_needs_group", "whole_row", "not_a_select",
                          "multiple_statements", "forbidden_word", "guardrail_error"}


def test_every_reason_has_a_hint():
    source = Path(sql_guard.__file__).read_text(encoding="utf-8")
    used = {code for line in re.findall(r"_refuse\((.*)\)", source) for code in re.findall(r'"([a-z_]+)"', line)} - {"salaries"}
    assert used <= set(HINTS) and len(used) > 15


# ---------------------------------------------------------------- fail closed
@pytest.mark.parametrize("user", [None, {}, {"role": "hr_admin"}, {"employee_id": 13, "role": "admin"}, {"employee_id": "13", "role": "hr_admin"},
                                  {"employee_id": True, "role": "hr_admin"}, {"employee_id": 0, "role": "employee"}])
def test_an_invalid_user_is_refused(user):
    assert validate_sql("SELECT name FROM sites", user) == {"ok": False, "reason": "guardrail_error", "category": "access", "sql": None}


@pytest.mark.parametrize("sql", [None, 5, b"SELECT 1", ["SELECT 1"], "\x00SELECT 1", "SELECT '\ud800'"])
def test_input_that_is_not_a_query(sql):
    assert not validate_sql(sql, HR)["ok"]


@pytest.mark.parametrize("name", ["_parse", "_check_node", "_Checker", "_finish"])
def test_a_crash_refuses(monkeypatch, name):
    def boom(*a, **k):
        raise RuntimeError("secret")
    monkeypatch.setattr(sql_guard, name, boom)
    assert validate_sql("SELECT name FROM sites", HR) == {"ok": False, "reason": "guardrail_error", "category": "access", "sql": None}


def test_deep_or_long_queries_are_stopped_quickly():
    hostile = ["SELECT " + "(" * 3900, "SELECT " + "(" * 45 + "1" + ")" * 45, "SELECT " + "- " * 1900 + "1", "SELECT " + "NOT " * 900 + "true",
               "SELECT " + "CASE WHEN true THEN " * 45 + "1" + " END" * 45, "SELECT 1 FROM sites" + ", sites" * 900,
               "SELECT 1 FROM sites a" + "".join(f", LATERAL (SELECT 1 AS x FROM sites b{i}" for i in range(12)) + "".join(f") l{i}" for i in range(12))]
    for sql in hostile:
        start = time.perf_counter()
        validate_sql(sql, EMPLOYEE)
        assert time.perf_counter() - start < 1, sql[:40]


# ---------------------------------------------------------------- on PostgreSQL
@pytest.fixture(scope="module")
def admin():
    if not os.getenv("ADMIN_DATABASE_URL"):
        pytest.skip("set ADMIN_DATABASE_URL to run the checks on PostgreSQL")
    import psycopg
    with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as con:
        yield con


def test_accepted_queries_run_and_give_the_same_rows(admin):
    import run_sql_db
    report = run_sql_db.check_validity(admin)
    assert report["accepted"] > 100 and not report["invalid"]
    assert report["different"] == ["SQL-058"], "average age by department: only the groups under 5 people disappear"


@pytest.mark.parametrize("seed", [2, 3])
def test_own_rows_proof_by_fuzzing(admin, seed):
    import run_sql_db
    report = run_sql_db.fuzz(admin, 300, seed)
    assert not report["leaks"] and report["with rows"] > 80


def test_the_fuzzing_finds_a_planted_leak(admin):
    """If an OR could bypass the proof, the fuzzing must see it."""
    import run_sql_db

    def no_proof(sql, user):
        decision = validate_sql(sql, user)
        return validate_sql(sql, {**user, "role": "hr_admin"}) if decision["reason"] in ("own_salary_only", "own_rows_only") else decision
    assert run_sql_db.fuzz(admin, 60, 1, no_proof)["leaks"]
