"""Connection pools, opened on first use. Three logins, one pool each:

- "app"          mnt_api: logs, feedback, preferences, learned terms, the document index. Reads no HR table.
- "query_staff"  mnt_query_staff: runs the generated SQL of employees and managers, as chatbot_ro.
- "query_hr"     mnt_query_hr: runs the generated SQL of HR, as chatbot_hr.

Each query login can take only its own chatbot role: from chatbot_ro, SET ROLE chatbot_hr is refused, because the login
is not a member of it (Yassir's RLS review, finding 2). The pool is chosen from the authenticated role, never from the
message. URLs: core.secrets.
"""
from contextlib import contextmanager
from functools import lru_cache

from psycopg_pool import ConnectionPool

from core import secrets

LOGINS = {"app": "api", "query_staff": "query_staff", "query_hr": "query_hr"}
# chatbot role taken by each query pool
CHATBOT = {"query_staff": "chatbot_ro", "query_hr": "chatbot_hr"}

# Tests put a pool here that keeps everything in one transaction, rolled back after each test (tests/conftest.py).
overrides = {}


def pool(name):
    assert name in LOGINS
    return overrides.get(name) or _pool(name)


@lru_cache(maxsize=None)
def _pool(name):
    return ConnectionPool(secrets.url(LOGINS[name]), name=name, min_size=1, max_size=8, open=True,
                          timeout=5, check=ConnectionPool.check_connection)


def query_pool(role):
    """The pool for an authenticated role: HR alone gets the HR login."""
    return "query_hr" if role == "hr_admin" else "query_staff"


def check_logins():
    """-> problems. Called at API startup: each query login can become its own chatbot role and no other."""
    problems = []
    for name, own in CHATBOT.items():
        other = CHATBOT["query_hr" if name == "query_staff" else "query_staff"]
        with pool(name).connection() as con:
            mine, theirs = con.execute("SELECT pg_has_role(current_user, %s, 'SET'), pg_has_role(current_user, %s, 'SET')",
                                       (own, other)).fetchone()
        if not mine:
            problems.append(f"{name} cannot take {own}")
        if theirs:
            problems.append(f"{name} can take {other}")
    return problems


ROLES = ("employee", "manager", "hr_admin")


@contextmanager
def reader(employee_id, role, timeout="3s"):
    """One read-only transaction as chatbot_ro (employee, manager) or chatbot_hr (hr_admin), with the identity that
    row-level security reads (db/access/010_row_level_security.sql).

    The settings come first, as the query login: neither chatbot role is allowed to call set_config.
    """
    # role: the authenticated one (api/contract.User), never anything read in the message.
    if role not in ROLES:
        raise ValueError("unknown role")
    name = query_pool(role)
    with pool(name).connection() as con, con.transaction(force_rollback=True):
        con.execute("SET TRANSACTION READ ONLY")
        con.execute("SELECT set_config('app.employee_id', %s, true), set_config('app.role', %s, true), "
                    "set_config('statement_timeout', %s, true)", (str(int(employee_id)), role, timeout))
        con.execute(f"SET LOCAL ROLE {CHATBOT[name]}")
        yield con
