"""Runs a validated query as chatbot_ro, limited to the rows this user may see.

Two independent layers: the filter added here on every sensitive table, and the row-level security of
db/access/*.sql, which reads app.employee_id and app.role.
"""
import datetime
import re
from dataclasses import dataclass, field
from decimal import Decimal

import sqlglot
from sqlglot import exp

from core.database import reader

MAX_ROWS = 200
# Access matrix of business_rules.md:24-32.
PAY = {"salaries"}
PERSONAL = {"leave_requests", "leave_balances", "training_enrollments", "performance_reviews"}
# Not part of the directory. birth_date: two accepted averages differing by one person gave that person's age
# (Yassir's RLS review, finding 1); employees and managers use the age views.
HR_COLUMNS = {"termination_reason", "status", "birth_date"}
HR_TABLES = {"applications"}
# Aggregate views (k >= 5 inside the view). The team salary is for managers (and HR).
MANAGER_VIEWS = {"v_my_team_salary"}
AGE_VIEWS = "birth_date is HR only: use v_age_by_department or v_age_by_site"
# The columns chatbot_ro may read (db/access/010_row_level_security.sql).
DIRECTORY = ("employee_id, employee_code, first_name, last_name, work_email, gender, hire_date, termination_date, "
             "contract_type, department_id, position_id, manager_id, site_id, work_mode, fte")
PARAMETER = "current_employee_id"

REPORTS = """WITH RECURSIVE team AS (
  SELECT employee_id FROM employees WHERE manager_id = %(me)s
  UNION SELECT e.employee_id FROM employees e JOIN team t ON e.manager_id = t.employee_id)
SELECT employee_id FROM team"""


class AccessDenied(Exception):
    pass


@dataclass
class Outcome:
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)


def _parse(sql):
    return sqlglot.parse_one(sql, read="postgres")


def _tables(tree):
    return {t.name.lower() for t in tree.find_all(exp.Table)}


def _is_me(node, columns):
    """True for "x.employee_id = :current_employee_id", either way round."""
    if not isinstance(node, exp.EQ):
        return False
    sides = (node.left, node.right), (node.right, node.left)
    return any(isinstance(a, exp.Column) and a.name.lower() in columns
               and isinstance(b, exp.Placeholder) and b.name == PARAMETER for a, b in sides)


def _own_rows(table):
    """The query around this table keeps only the user's own rows.

    "Average salary of my department" also mentions the user, but in a subquery beside the table.
    """
    select = table.find_ancestor(exp.Select)
    while select:
        conditions = [select.args.get("where")] + [j.args.get("on") for j in select.args.get("joins") or []]
        for c in filter(None, conditions):
            c = c.this if isinstance(c, exp.Where) else c
            parts = c.flatten() if isinstance(c, exp.And) else [c]
            if any(_is_me(p.unnest(), {"employee_id"}) for p in parts):
                return True
        select = select.find_ancestor(exp.Select)
    return False


def _only_own(tree, names):
    return all(_own_rows(t) for t in tree.find_all(exp.Table) if t.name.lower() in names)


IDENTITY = {"first_name", "last_name", "employee_id", "employee_code", "work_email"}


def check_birth_dates(tree):
    """Aggregates only, whatever the role (data dictionary, employees.birth_date)."""
    if not any(c.name.lower() == "birth_date" for c in tree.find_all(exp.Column)):
        return
    for select in tree.find_all(exp.Select):
        for shown in select.expressions:
            personal = any(c.name.lower() in IDENTITY | {"birth_date"} and not c.find_ancestor(exp.AggFunc)
                           for c in shown.find_all(exp.Column))
            if personal:
                raise AccessDenied("birth date of a person")


WITH_STATUS = {"leave_requests", "training_enrollments", "job_postings"}     # their own status column


def _hr_columns(tree):
    """Columns of employees that only HR reads. "status" alone belongs to employees only when no other table has one."""
    aliases = {t.alias_or_name.lower(): t.name.lower() for t in tree.find_all(exp.Table)}
    found = set()
    for c in tree.find_all(exp.Column):
        name = c.name.lower()
        if name not in HR_COLUMNS:
            continue
        table = aliases.get(c.table.lower()) if c.table else None
        if name != "status" or table == "employees" or (not c.table and not set(aliases.values()) & WITH_STATUS
                                                        and "employees" in aliases.values()):
            found.add(name)
    return found


def check_scope(sql, user, named_people, team):
    """Refuses questions about data outside the user's rights.

    The row filter alone would be safe but misleading: "the average salary" would quietly become one's own.
    """
    if user["role"] == "hr_admin":
        return
    tree = _parse(sql)
    tables, me = _tables(tree), user["employee_id"]
    others = set(named_people) - {me}
    if tables & HR_TABLES:
        raise AccessDenied("table reserved to HR")
    if tables & MANAGER_VIEWS and user["role"] != "manager":
        raise AccessDenied("team salary reserved to managers")
    hr_columns = _hr_columns(tree)
    if hr_columns == {"birth_date"}:
        raise AccessDenied(AGE_VIEWS)
    if hr_columns:
        raise AccessDenied("column reserved to HR")
    if tables & PAY and (others or not _only_own(tree, PAY)):
        raise AccessDenied("salaries of others")
    if tables & PERSONAL and (others or not _only_own(tree, PERSONAL)):
        about_team = any(_is_me(n, {"manager_id"}) for n in tree.find_all(exp.EQ))
        if user["role"] != "manager" or others - team or not (others or about_team):
            raise AccessDenied("personal data of others")


def _scoped(tree):
    """Replaces every sensitive table by the rows this user may see, and employees by its directory columns."""
    for table in list(tree.find_all(exp.Table)):
        name = table.name.lower()
        if name in PAY | PERSONAL:
            ids = "mnt_pay_ids" if name in PAY else "mnt_personal_ids"
            rows = _parse(f"SELECT * FROM public.{name} WHERE employee_id = ANY(:{ids})").subquery(table.alias_or_name)
            table.replace(rows)
        elif name == "employees":
            table.replace(_parse(f"SELECT {DIRECTORY} FROM public.employees").subquery(table.alias_or_name))
    return tree


def _driver_sql(tree):
    """SQL for psycopg: named parameters kept, every other % doubled."""
    parts = re.split(r"(%\(\w+\)s)", tree.sql(dialect="postgres"))
    return "".join(p if i % 2 else p.replace("%", "%%") for i, p in enumerate(parts))


def _round(value):
    """2 decimals, 4 under 1. The long digits of an unrounded average can look like a NIR to the output guard."""
    return round(value, 2 if abs(value) >= 1 else 4)


def _json(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else _round(float(value))
    if isinstance(value, float):
        return value if value.is_integer() or value != value else _round(value)
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, datetime.timedelta):
        return value.days
    return value


def display_sql(sql, user):
    """The query with the bound parameter written out: readable, and runnable as is."""
    return re.sub(rf":{PARAMETER}\b", str(int(user["employee_id"])), sql)


def run(sql, user, named_people=()):
    me, role = int(user["employee_id"]), user["role"]
    with reader(me, role) as con:
        tree, params = _parse(sql), {PARAMETER: me}
        # The validator refuses anything but SELECT; this is the last word. A lone SET ROLE or SET app.role would
        # otherwise run (one statement, prepared or not), and set_config being revoked does not stop the SET statement.
        # What runs is the tree rendered again (_driver_sql), so it is a query whatever the text said.
        if not isinstance(tree, exp.Query):
            raise AccessDenied("not a query")
        check_birth_dates(tree)
        if role != "hr_admin":
            team = {r[0] for r in con.execute(REPORTS, {"me": me})} if role == "manager" else set()
            check_scope(sql, user, named_people, team)
            tree = _scoped(tree)
            params |= {"mnt_pay_ids": [me], "mnt_personal_ids": [me, *team]}
        # prepare=True: the server then refuses more than one statement.
        cur = con.execute(_driver_sql(tree), params, prepare=True)
        return Outcome([d.name for d in cur.description], [[_json(v) for v in r] for r in cur.fetchmany(MAX_ROWS)])
