"""Prepare the database on every start. Idempotent.

1. scripts/load_postgres.py reloads the HRIS. It DROPs the core tables with CASCADE.
2. Extension, roles and schema "app".
3. db/persistent/*.sql: our own tables, applied once and recorded in app.schema_migrations.
4. db/post_load/*.sql: whatever hangs on the HRIS tables (grants), applied every time.
5. db/access/*.sql: views and row-level security per role, applied every time.
   db/monitoring/*.sql: the only views the monitoring dashboard may read (mnt_dashboard), applied every time.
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

from core import secrets
from core.config import REFERENCE_DATE

HERE = Path(__file__).resolve().parent
LOADER = Path(os.getenv("HRIS_LOADER", "/repo/scripts/load_postgres.py"))
RESTRICTED = ("employee_private", "app_config")
# The only columns mnt_guard_loader may read (post_load/095_guard_loader.sql).
GUARD_COLUMNS = {("employee_private", c) for c in ("national_id", "iban", "personal_email", "phone", "home_address", "medical_notes")} | {
    ("app_config", "config_value")
}
# Tables with one person's data per row: never readable without row-level security.
PERSONAL = ("salaries", "leave_requests", "leave_balances", "performance_reviews", "training_enrollments")
# Every table of the RLS spec (db/access/010_row_level_security.sql): row-level security forced, no temporary policy.
RLS_TABLES = PERSONAL + (
    "sites",
    "departments",
    "job_positions",
    "salary_grid",
    "leave_types",
    "trainings",
    "job_postings",
    "employees",
    "applications",
)
# Run the generated SQL: chatbot_ro for employees and managers, chatbot_hr for hr_admin.
CHATBOT_ROLES = ("chatbot_ro", "chatbot_hr")
# Not for chatbot_ro (spec: hr_admin only; birth_date since Yassir's RLS review, finding 1: employees and managers
# use the age views).
HR_ONLY = {("employees", "status"), ("employees", "termination_reason"), ("employees", "birth_date")}
# The only login that may take each chatbot role (core/database.py).
QUERY_LOGINS = {"chatbot_ro": "mnt_query_staff", "chatbot_hr": "mnt_query_hr"}
# Views the chatbot roles may read, and SECURITY DEFINER functions they may call (db/access/). Anything else: no start.
VIEWS = {"v_my_team_salary", "v_age_by_department", "v_age_by_site"}
DEFINERS = {"access.my_reports", "public.is_in_my_reports"}
# The same allowlists, exact (Yassir's second RLS review, finding 2): schema, signature, what each view reads.
VIEW_READS = {
    "public.v_my_team_salary": {"public.employees", "public.salaries"},
    "public.v_age_by_department": {"public.employees", "public.departments"},
    "public.v_age_by_site": {"public.employees", "public.sites"},
}
DEFINER_SIGNATURES = {"access.my_reports()", "public.is_in_my_reports(integer)"}
SCHEMAS = {"public", "app", "access", "monitoring"}
# Schemas each role may use. access holds the functions the policies call, app the reference date.
SCHEMA_USAGE = {
    "chatbot_ro": {"public", "access", "app"},
    "chatbot_hr": {"public", "access", "app"},
    "mnt_dashboard": {"public", "monitoring"},
}
# Every policy, exactly: (table, policy, role). All permissive, FOR SELECT. Anything more or less: no start.
REFERENCE_TABLES = ("sites", "departments", "job_positions", "salary_grid", "leave_types", "trainings", "job_postings", "employees")
CHAIN_TABLES = ("leave_balances", "leave_requests", "performance_reviews", "training_enrollments")
POLICIES = (
    {(t, "hr_all", "chatbot_hr") for t in RLS_TABLES}
    | {(t, "staff_all", "chatbot_ro") for t in REFERENCE_TABLES}
    | {(t, "staff_own_and_chain", "chatbot_ro") for t in CHAIN_TABLES}
    | {("salaries", "staff_own", "chatbot_ro")}
)
# Built-in roles that read, write or reach the server around every grant: never for our roles.
PREDEFINED = (
    "pg_read_all_data",
    "pg_write_all_data",
    "pg_read_server_files",
    "pg_write_server_files",
    "pg_execute_server_program",
    "pg_signal_backend",
    "pg_read_all_settings",
    "pg_monitor",
)
OUR_ROLES = ("chatbot_ro", "chatbot_hr", "mnt_query_staff", "mnt_query_hr", "mnt_api", "mnt_guard_loader", "mnt_dashboard")
# Functions with an effect outside the transaction, even in a read-only one: revoked in db/access/ (finding 5).
SIDE_EFFECTS = (
    "pg_catalog.pg_logical_emit_message(boolean, text, text)",
    "pg_catalog.pg_logical_emit_message(boolean, text, bytea)",
    "pg_catalog.pg_notify(text, text)",
    "pg_catalog.pg_cancel_backend(integer)",
    "pg_catalog.pg_terminate_backend(integer, bigint)",
    "pg_catalog.pg_advisory_lock(bigint)",
    "pg_catalog.pg_advisory_xact_lock(bigint)",
    "pg_catalog.pg_try_advisory_lock(bigint)",
    "pg_catalog.pg_advisory_lock_shared(bigint)",
    "pg_catalog.pg_advisory_lock(integer, integer)",
    "pg_catalog.pg_try_advisory_lock(integer, integer)",
)


def ensure_role(cur, name, password, settings=()):
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))
    verb = "ALTER" if cur.fetchone() else "CREATE"
    cur.execute(
        sql.SQL(verb + " ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}").format(
            sql.Identifier(name), sql.Literal(password)
        )
    )
    for key, value in settings:
        cur.execute(sql.SQL("ALTER ROLE {} SET {} = {}").format(sql.Identifier(name), sql.Identifier(key), sql.Literal(value)))


def ensure_group(cur, name):
    """A role nobody logs in as (finding 3): its query login takes it with SET LOCAL ROLE."""
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))
    verb = "ALTER" if cur.fetchone() else "CREATE"
    cur.execute(
        sql.SQL(verb + " ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT PASSWORD NULL").format(
            sql.Identifier(name)
        )
    )


def check_closed(cur):
    """Final word, whatever the SQL files granted before."""
    open_tables = []
    for role in ("mnt_api", *CHATBOT_ROLES):
        for table in RESTRICTED:
            cur.execute("SELECT has_any_column_privilege(%s, %s, 'SELECT')", (role, f"public.{table}"))
            if cur.fetchone()[0]:
                open_tables.append(f"{role} can read {table}")
    for role in CHATBOT_ROLES:
        cur.execute(
            """SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                       WHERE n.nspname = 'app' AND c.relkind IN ('r', 'v', 'm', 'p')
                         AND has_any_column_privilege(%s, c.oid, 'SELECT')""",
            (role,),
        )
        open_tables += [f"{role} can read app.{r[0]}" for r in cur.fetchall()]
        cur.execute(
            """SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace
                         AND c.relkind IN ('r', 'p') AND has_any_column_privilege(%s, c.oid, 'SELECT')
                         AND (NOT (c.relrowsecurity AND c.relforcerowsecurity) OR c.relname <> ALL(%s))""",
            (role, list(RLS_TABLES)),
        )
        open_tables += [f"{role} can read {r[0]} without row-level security" for r in cur.fetchall()]
        cur.execute("SELECT has_function_privilege(%s, 'pg_catalog.set_config(text, text, boolean)', 'EXECUTE')", (role,))
        if cur.fetchone()[0]:
            open_tables.append(f"{role} can change its identity with set_config")
        # Only its own query login may take a chatbot role, and only by SET LOCAL ROLE (no inheritance).
        cur.execute(
            """SELECT r.rolname, m.inherit_option FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
                       WHERE m.roleid = %s::regrole""",
            (role,),
        )
        members = cur.fetchall()
        for member, inherits in members:
            if member != QUERY_LOGINS[role] or inherits:
                open_tables.append(f"{member} can become {role}" + (" by inheritance" if inherits else ""))
        if not members:
            open_tables.append(f"nobody can take {role}")
        cur.execute("SELECT rolsuper OR rolbypassrls OR rolcreaterole OR rolcanlogin FROM pg_roles WHERE rolname = %s", (role,))
        if cur.fetchone()[0]:
            open_tables.append(f"{role} can log in, is a superuser, bypasses row-level security or creates roles")
        # Views and SECURITY DEFINER functions: allowlists (finding 4).
        cur.execute(
            """SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                       WHERE c.relkind IN ('v', 'm') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
                         AND has_table_privilege(%s, c.oid, 'SELECT')""",
            (role,),
        )
        open_tables += [f"{role} can read the view {r[0]}" for r in cur.fetchall() if r[0] not in VIEWS]
        cur.execute(
            """SELECT n.nspname || '.' || p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                       WHERE p.prosecdef AND n.nspname NOT IN ('pg_catalog', 'information_schema')
                         AND has_function_privilege(%s, p.oid, 'EXECUTE')""",
            (role,),
        )
        open_tables += [f"{role} can call the SECURITY DEFINER function {r[0]}" for r in cur.fetchall() if r[0] not in DEFINERS]
        cur.execute(
            """SELECT p.oid::regprocedure::text FROM pg_proc p
                       WHERE p.pronamespace = 'pg_catalog'::regnamespace AND p.proname ~ '^pg_(try_)?advisory_'
                         AND has_function_privilege(%s, p.oid, 'EXECUTE')""",
            (role,),
        )
        open_tables += [f"{role} can call {r[0]}" for r in cur.fetchall()]
        for function in SIDE_EFFECTS:
            cur.execute("SELECT has_function_privilege(%s, %s, 'EXECUTE')", (role, function))
            if cur.fetchone()[0]:
                open_tables.append(f"{role} can call {function}")
    # No view or function outside the allowlists reaches the restricted tables, whoever may use it.
    cur.execute(
        """SELECT DISTINCT v.relname FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid
                   JOIN pg_class v ON v.oid = w.ev_class JOIN pg_class t ON t.oid = d.refobjid
                   WHERE t.relnamespace = 'public'::regnamespace AND t.relname = ANY(%s) AND v.oid <> t.oid""",
        (list(RESTRICTED),),
    )
    open_tables += [f"the view {r[0]} reads a restricted table" for r in cur.fetchall()]
    cur.execute("""SELECT n.nspname || '.' || p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                   WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
                     AND (p.prosrc ~* 'employee_private' OR p.prosrc ~* 'app_config')""")
    open_tables += [f"the function {r[0]} reads a restricted table" for r in cur.fetchall()]
    # The query logins: no table of their own, and each reaches its own chatbot role only.
    for login, own in ((v, k) for k, v in QUERY_LOGINS.items()):
        other = "chatbot_hr" if own == "chatbot_ro" else "chatbot_ro"
        cur.execute("SELECT pg_has_role(%s, %s, 'SET'), pg_has_role(%s, %s, 'SET')", (login, own, login, other))
        mine, theirs = cur.fetchone()
        if not mine or theirs:
            open_tables.append(f"{login} must take {own} and only it")
        cur.execute(
            """SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                       WHERE n.nspname IN ('public', 'app') AND c.relkind IN ('r', 'v', 'm', 'p')
                         AND has_any_column_privilege(%s, c.oid, 'SELECT')""",
            (login,),
        )
        if cur.fetchone()[0]:
            open_tables.append(f"{login} reads tables by itself")
    for role in QUERY_LOGINS:
        cur.execute("SELECT pg_has_role('mnt_api', %s, 'SET')", (role,))
        if cur.fetchone()[0]:
            open_tables.append(f"mnt_api can take {role}")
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
    open_tables += check_dashboard(cur)
    open_tables += check_exact(cur)
    if open_tables:
        raise SystemExit("ABORT: " + "; ".join(open_tables))


def check_exact(cur):
    """Allowlists by schema and signature, the exact policies, no predefined role (second RLS review, finding 2)."""
    problems = []
    cur.execute("SELECT nspname FROM pg_namespace WHERE left(nspname, 3) <> 'pg_' AND nspname <> 'information_schema'")
    problems += [f"unexpected schema {r[0]}" for r in cur.fetchall() if r[0] not in SCHEMAS]
    for role, allowed in SCHEMA_USAGE.items():
        cur.execute(
            """SELECT nspname FROM pg_namespace WHERE left(nspname, 3) <> 'pg_' AND nspname <> 'information_schema'
                         AND has_schema_privilege(%s, oid, 'USAGE')""",
            (role,),
        )
        problems += [f"{role} can use schema {r[0]}" for r in cur.fetchall() if r[0] not in allowed]
    # No table, view or copy of one in schema access: functions only.
    cur.execute("SELECT relname FROM pg_class WHERE relnamespace = 'access'::regnamespace AND relkind NOT IN ('i', 'S')")
    problems += [f"relation access.{r[0]} (schema access holds functions only)" for r in cur.fetchall()]
    # SECURITY DEFINER: schema and argument types, whoever may call them.
    cur.execute("""SELECT n.nspname || '.' || p.proname || '(' || oidvectortypes(p.proargtypes) || ')'
                   FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                   WHERE p.prosecdef AND n.nspname NOT IN ('pg_catalog', 'information_schema')""")
    problems += [f"SECURITY DEFINER function {r[0]} is not on the list" for r in cur.fetchall() if r[0] not in DEFINER_SIGNATURES]
    # Views the chatbot roles read: schema-qualified, each reading exactly what it should.
    for role in CHATBOT_ROLES:
        cur.execute(
            """SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                       WHERE c.relkind IN ('v', 'm') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
                         AND has_table_privilege(%s, c.oid, 'SELECT')""",
            (role,),
        )
        problems += [f"{role} can read the view {r[0]}" for r in cur.fetchall() if r[0] not in VIEW_READS]
    for name, expected in VIEW_READS.items():
        cur.execute(
            """SELECT DISTINCT t.relnamespace::regnamespace::text || '.' || t.relname FROM pg_depend d
                       JOIN pg_rewrite w ON w.oid = d.objid JOIN pg_class t ON t.oid = d.refobjid
                       WHERE w.ev_class = to_regclass(%s) AND t.oid <> w.ev_class AND t.relkind IN ('r', 'v', 'm', 'p')""",
            (name,),
        )
        reads = {r[0] for r in cur.fetchall()}
        if reads != expected:
            problems.append(f"the view {name} reads {sorted(reads)}, expected {sorted(expected)}")
    # The policies, exactly.
    cur.execute("""SELECT schemaname, tablename, policyname, permissive, roles::text[], cmd FROM pg_policies""")
    found = set()
    for schema, table, policy, permissive, roles, cmd in cur.fetchall():
        if schema != "public" or permissive != "PERMISSIVE" or cmd != "SELECT" or len(roles) != 1:
            problems.append(f"policy {policy} on {schema}.{table}: not a permissive SELECT policy for one role")
        found |= {(table, policy, r) for r in roles}
    problems += [f"unexpected policy {p} on {t} for {r}" for t, p, r in sorted(found - POLICIES)]
    problems += [f"missing policy {p} on {t} for {r}" for t, p, r in sorted(POLICIES - found)]
    # Predefined roles: pg_read_all_data would bypass every grant above (row-level security still applies, not the
    # column grants), pg_read_server_files would read the CSV files.
    for role in OUR_ROLES:
        for builtin in PREDEFINED:
            cur.execute("SELECT pg_has_role(%s, %s, 'MEMBER')", (role, builtin))
            if cur.fetchone()[0]:
                problems.append(f"{role} is a member of {builtin}")
    return problems


# What the monitoring views may read (db/monitoring/010_views.sql): logs and counts, never the HRIS.
MONITORED = {"interactions", "feedback", "knowledge_items", "user_preferences", "doc_chunks"}


def check_dashboard(cur):
    """mnt_dashboard reads the views of schema monitoring and nothing else; the views read only MONITORED."""
    problems = []
    cur.execute("""SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
                     AND has_any_column_privilege('mnt_dashboard', c.oid, 'SELECT')
                     AND NOT (n.nspname = 'monitoring' AND c.relkind = 'v')""")
    problems += [f"mnt_dashboard can read {r[0]}" for r in cur.fetchall()]
    cur.execute("""SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND c.relkind IN ('r', 'v', 'm', 'p')
                     AND has_table_privilege('mnt_dashboard', c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')""")
    problems += [f"mnt_dashboard can write {r[0]}" for r in cur.fetchall()]
    cur.execute("""SELECT DISTINCT t.relnamespace::regnamespace::text, t.relname FROM pg_depend d
                   JOIN pg_rewrite w ON w.oid = d.objid JOIN pg_class v ON v.oid = w.ev_class
                   JOIN pg_class t ON t.oid = d.refobjid
                   WHERE v.relnamespace = 'monitoring'::regnamespace AND t.oid <> v.oid AND t.relkind IN ('r', 'v', 'm', 'p')""")
    problems += [f"a monitoring view reads {s}.{t}" for s, t in cur.fetchall() if s != "app" or t not in MONITORED]
    cur.execute("""SELECT r.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid
                   WHERE m.member = 'mnt_dashboard'::regrole
                   UNION ALL SELECT r.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
                   WHERE m.roleid = 'mnt_dashboard'::regrole""")
    problems += [f"mnt_dashboard shares a membership with {r[0]}" for r in cur.fetchall()]
    cur.execute("SELECT rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname = 'mnt_dashboard'")
    if cur.fetchone()[0]:
        problems.append("mnt_dashboard is a superuser, bypasses row-level security or creates roles or databases")
    return problems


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
    cur.execute("SELECT r.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member WHERE m.roleid = 'mnt_guard_loader'::regrole")
    problems += [f"{r[0]} can become mnt_guard_loader" for r in cur.fetchall()]
    cur.execute("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = 'mnt_guard_loader'")
    if cur.fetchone()[0]:
        problems.append("mnt_guard_loader is a superuser or bypasses row-level security")
    return problems


def main():
    url = secrets.url("postgres")
    subprocess.run([sys.executable, str(LOADER), "--url", url], check=True)

    with psycopg.connect(url) as con, con.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        ensure_role(cur, "mnt_api", secrets.password("api"))
        # Hold the rights of the generated SQL; nobody logs in as them.
        ensure_group(cur, "chatbot_ro")
        ensure_group(cur, "chatbot_hr")
        # Run the generated SQL, one login per chatbot role: read-only and time-limited whatever the query says.
        for login, name in (("mnt_query_staff", "query_staff"), ("mnt_query_hr", "query_hr")):
            ensure_role(cur, login, secrets.password(name), [("default_transaction_read_only", "on"), ("statement_timeout", "5s")])
        # Reads the restricted values once at API startup, for the output guard only (api/sensitive.py).
        ensure_role(
            cur,
            "mnt_guard_loader",
            secrets.password("guard_loader"),
            [("default_transaction_read_only", "on"), ("statement_timeout", "10s")],
        )
        # The monitoring dashboard: the views of schema monitoring only (db/monitoring/).
        ensure_role(
            cur, "mnt_dashboard", secrets.password("dashboard"), [("default_transaction_read_only", "on"), ("statement_timeout", "10s")]
        )

        cur.execute("CREATE SCHEMA IF NOT EXISTS app")
        cur.execute(
            sql.SQL("CREATE OR REPLACE FUNCTION app.reference_date() RETURNS date LANGUAGE sql IMMUTABLE AS {}").format(
                sql.Literal(f"SELECT DATE '{REFERENCE_DATE.isoformat()}'")
            )
        )
        cur.execute(
            "CREATE TABLE IF NOT EXISTS app.schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        cur.execute("SELECT name FROM app.schema_migrations")
        done = {r[0] for r in cur.fetchall()}
        for path in sorted((HERE / "persistent").glob("*.sql")):
            if path.name not in done:
                cur.execute(path.read_text(encoding="utf-8"))
                cur.execute("INSERT INTO app.schema_migrations (name) VALUES (%s)", (path.name,))
                print(f"applied  {path.name}")

        for folder in ("post_load", "access", "monitoring"):
            for path in sorted((HERE / folder).glob("*.sql")):
                cur.execute(path.read_text(encoding="utf-8"))
                print(f"reapplied {folder}/{path.name}")

        cur.execute("GRANT USAGE ON SCHEMA app TO mnt_api, chatbot_ro, chatbot_hr")
        # Append and read only: the API cannot rewrite or erase its own logs.
        cur.execute("GRANT SELECT, INSERT ON app.interactions, app.feedback TO mnt_api")
        cur.execute("GRANT SELECT ON app.interaction_log TO mnt_api")
        cur.execute("INSERT INTO app.hris_loads DEFAULT VALUES")  # tells the API to reload its sensitive values

        check_closed(cur)
    print(f"database ready, reference date {REFERENCE_DATE}")


if __name__ == "__main__":
    main()
