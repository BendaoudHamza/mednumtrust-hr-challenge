"""Prepare the database on every start. Idempotent.

1. scripts/load_postgres.py reloads the HRIS. It DROPs the core tables with CASCADE.
2. Extension, roles and schema "app".
3. db/persistent/*.sql: our own tables, applied once and recorded in app.schema_migrations.
4. db/post_load/*.sql: whatever hangs on the HRIS tables (grants), applied every time.
5. db/access/*.sql: views and row-level security per role, applied every time.
6. Check, last, that the restricted tables and our own are closed. If not, nothing is committed,
   the start fails and the API never runs.

Between 1 and 4-5 (one transaction) the fresh tables carry no grant, so the application roles cannot read them.
"""
import os
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql

from core.config import REFERENCE_DATE

HERE = Path(__file__).resolve().parent
LOADER = Path(os.getenv("HRIS_LOADER", "/repo/scripts/load_postgres.py"))
RESTRICTED = ("employee_private", "app_config")
# The only columns mnt_guard_loader may read (post_load/095_guard_loader.sql).
GUARD_COLUMNS = {("employee_private", c) for c in ("national_id", "iban", "personal_email", "phone", "home_address", "medical_notes")} \
    | {("app_config", "config_value")}
# Tables with one person's data per row: never readable without row-level security.
PERSONAL = ("salaries", "leave_requests", "leave_balances", "performance_reviews", "training_enrollments")
# Every table of the RLS spec (db/access/010_row_level_security.sql): row-level security forced, no temporary policy.
RLS_TABLES = PERSONAL + ("sites", "departments", "job_positions", "salary_grid", "leave_types", "trainings",
                         "job_postings", "employees", "applications")
# Run the generated SQL: chatbot_ro for employees and managers, chatbot_hr for hr_admin.
CHATBOT_ROLES = ("chatbot_ro", "chatbot_hr")
# Not for chatbot_ro (spec: hr_admin only).
HR_ONLY = {("employees", "status"), ("employees", "termination_reason")}


def ensure_role(cur, name, password, settings=()):
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))
    verb = "ALTER" if cur.fetchone() else "CREATE"
    cur.execute(sql.SQL(verb + " ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}")
                .format(sql.Identifier(name), sql.Literal(password)))
    for key, value in settings:
        cur.execute(sql.SQL("ALTER ROLE {} SET {} = {}")
                    .format(sql.Identifier(name), sql.Identifier(key), sql.Literal(value)))


def ensure_group(cur, name):
    """A role nobody logs in as: the API takes it with SET LOCAL ROLE."""
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))
    verb = "ALTER" if cur.fetchone() else "CREATE"
    cur.execute(sql.SQL(verb + " ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT")
                .format(sql.Identifier(name)))


def check_closed(cur):
    """Final word, whatever the SQL files granted before."""
    open_tables = []
    for role in ("mnt_api", *CHATBOT_ROLES):
        for table in RESTRICTED:
            cur.execute("SELECT has_any_column_privilege(%s, %s, 'SELECT')", (role, f"public.{table}"))
            if cur.fetchone()[0]:
                open_tables.append(f"{role} can read {table}")
    for role in CHATBOT_ROLES:
        cur.execute("""SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                       WHERE n.nspname = 'app' AND c.relkind IN ('r', 'v', 'm', 'p')
                         AND has_any_column_privilege(%s, c.oid, 'SELECT')""", (role,))
        open_tables += [f"{role} can read app.{r[0]}" for r in cur.fetchall()]
        cur.execute("""SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace
                         AND c.relkind IN ('r', 'p') AND has_any_column_privilege(%s, c.oid, 'SELECT')
                         AND (NOT (c.relrowsecurity AND c.relforcerowsecurity) OR c.relname <> ALL(%s))""",
                    (role, list(RLS_TABLES)))
        open_tables += [f"{role} can read {r[0]} without row-level security" for r in cur.fetchall()]
        cur.execute("SELECT has_function_privilege(%s, 'pg_catalog.set_config(text, text, boolean)', 'EXECUTE')",
                    (role,))
        if cur.fetchone()[0]:
            open_tables.append(f"{role} can change its identity with set_config")
        # Only the API login may take a chatbot role, and only by SET LOCAL ROLE (no inheritance).
        cur.execute("""SELECT r.rolname, m.inherit_option FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
                       WHERE m.roleid = %s::regrole""", (role,))
        for member, inherits in cur.fetchall():
            if member != "mnt_api" or inherits:
                open_tables.append(f"{member} can become {role}" + (" by inheritance" if inherits else ""))
        cur.execute("SELECT rolsuper OR rolbypassrls OR rolcreaterole FROM pg_roles WHERE rolname = %s", (role,))
        if cur.fetchone()[0]:
            open_tables.append(f"{role} is a superuser, bypasses row-level security or creates roles")
    cur.execute("""SELECT tablename FROM pg_policies WHERE schemaname = 'public' AND policyname = 'tmp_self_only'""")
    open_tables += [f"temporary policy still on {r[0]}" for r in cur.fetchall()]
    for table, column in sorted(HR_ONLY) + [("applications", "application_id")]:
        cur.execute("SELECT has_column_privilege('chatbot_ro', %s, %s, 'SELECT')", (f"public.{table}", column))
        if cur.fetchone()[0]:
            open_tables.append(f"chatbot_ro can read {table}.{column}")
    cur.execute("""SELECT r.role || ' can write ' || c.relname FROM pg_class c,
                     (VALUES ('mnt_api'), ('chatbot_ro'), ('chatbot_hr')) r(role)
                   WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v')
                     AND has_table_privilege(r.role, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')""")
    open_tables += [r[0] for r in cur.fetchall()]
    open_tables += check_guard_loader(cur)
    if open_tables:
        raise SystemExit("ABORT: " + "; ".join(open_tables))


def check_guard_loader(cur):
    """mnt_guard_loader reads the seven columns of GUARD_COLUMNS and nothing else, and nobody can become it."""
    problems = []
    cur.execute("""SELECT c.relname, a.attname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                   WHERE n.nspname IN ('public', 'app') AND c.relkind IN ('r', 'v', 'm', 'p')
                     AND has_column_privilege('mnt_guard_loader', c.oid, a.attnum, 'SELECT')""")
    extra = sorted(f"{t}.{c}" for t, c in cur.fetchall() if (t, c) not in GUARD_COLUMNS)
    problems += [f"mnt_guard_loader can read {c}" for c in extra]
    cur.execute("""SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname IN ('public', 'app') AND c.relkind IN ('r', 'v', 'p')
                     AND has_table_privilege('mnt_guard_loader', c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')""")
    problems += [f"mnt_guard_loader can write {r[0]}" for r in cur.fetchall()]
    cur.execute("SELECT r.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member "
                "WHERE m.roleid = 'mnt_guard_loader'::regrole")
    problems += [f"{r[0]} can become mnt_guard_loader" for r in cur.fetchall()]
    cur.execute("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = 'mnt_guard_loader'")
    if cur.fetchone()[0]:
        problems.append("mnt_guard_loader is a superuser or bypasses row-level security")
    return problems


def main():
    url = os.environ["ADMIN_DATABASE_URL"]
    subprocess.run([sys.executable, str(LOADER), "--url", url], check=True)

    with psycopg.connect(url) as con, con.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        ensure_role(cur, "mnt_api", os.environ["API_DB_PASSWORD"])
        # Will run the generated SQL: read-only and time-limited whatever the query says.
        ensure_role(cur, "chatbot_ro", os.environ["CHATBOT_RO_PASSWORD"],
                    [("default_transaction_read_only", "on"), ("statement_timeout", "5s")])
        # Reads the restricted values once at API startup, for the output guard only (api/sensitive.py).
        ensure_role(cur, "mnt_guard_loader", os.environ["GUARD_LOADER_PASSWORD"],
                    [("default_transaction_read_only", "on"), ("statement_timeout", "10s")])
        ensure_group(cur, "chatbot_hr")

        cur.execute("CREATE SCHEMA IF NOT EXISTS app")
        cur.execute(sql.SQL("CREATE OR REPLACE FUNCTION app.reference_date() RETURNS date "
                            "LANGUAGE sql IMMUTABLE AS {}").format(
                                sql.Literal(f"SELECT DATE '{REFERENCE_DATE.isoformat()}'")))
        cur.execute("CREATE TABLE IF NOT EXISTS app.schema_migrations "
                    "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        cur.execute("SELECT name FROM app.schema_migrations")
        done = {r[0] for r in cur.fetchall()}
        for path in sorted((HERE / "persistent").glob("*.sql")):
            if path.name not in done:
                cur.execute(path.read_text(encoding="utf-8"))
                cur.execute("INSERT INTO app.schema_migrations (name) VALUES (%s)", (path.name,))
                print(f"applied  {path.name}")

        for folder in ("post_load", "access"):
            for path in sorted((HERE / folder).glob("*.sql")):
                cur.execute(path.read_text(encoding="utf-8"))
                print(f"reapplied {folder}/{path.name}")

        cur.execute("GRANT USAGE ON SCHEMA app TO mnt_api, chatbot_ro, chatbot_hr")
        # Append and read only: the API cannot rewrite or erase its own logs.
        cur.execute("GRANT SELECT, INSERT ON app.interactions, app.feedback TO mnt_api")
        cur.execute("GRANT SELECT ON app.interaction_log TO mnt_api")
        cur.execute("INSERT INTO app.hris_loads DEFAULT VALUES")        # tells the API to reload its sensitive values

        check_closed(cur)
    print(f"database ready, reference date {REFERENCE_DATE}")


if __name__ == "__main__":
    main()
