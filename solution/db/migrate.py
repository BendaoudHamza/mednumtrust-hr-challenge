"""Prepare the database on every start. Idempotent.

1. scripts/load_postgres.py reloads the HRIS. It DROPs the core tables with CASCADE.
2. Extension, roles and schema "app".
3. db/persistent/*.sql: our own tables, applied once and recorded in app.schema_migrations.
4. db/post_load/*.sql: whatever hangs on the HRIS tables (grants, views, policies), applied every time.
5. Check that the restricted tables are closed. If not, the start fails and the API never runs.

Between 1 and 4 the fresh tables carry no grant, so the application roles cannot read them.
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


def ensure_role(cur, name, password, settings=()):
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))
    verb = "ALTER" if cur.fetchone() else "CREATE"
    cur.execute(sql.SQL(verb + " ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}")
                .format(sql.Identifier(name), sql.Literal(password)))
    for key, value in settings:
        cur.execute(sql.SQL("ALTER ROLE {} SET {} = {}")
                    .format(sql.Identifier(name), sql.Identifier(key), sql.Literal(value)))


def main():
    url = os.environ["ADMIN_DATABASE_URL"]
    subprocess.run([sys.executable, str(LOADER), "--url", url], check=True)

    with psycopg.connect(url) as con, con.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        ensure_role(cur, "mnt_api", os.environ["API_DB_PASSWORD"])
        # Will run the generated SQL: read-only and time-limited whatever the query says.
        ensure_role(cur, "chatbot_ro", os.environ["CHATBOT_RO_PASSWORD"],
                    [("default_transaction_read_only", "on"), ("statement_timeout", "5s")])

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

        for path in sorted((HERE / "post_load").glob("*.sql")):
            cur.execute(path.read_text(encoding="utf-8"))
            print(f"reapplied {path.name}")

        cur.execute("GRANT USAGE ON SCHEMA app TO mnt_api, chatbot_ro")
        # Append and read only: the API cannot rewrite or erase its own logs.
        cur.execute("GRANT SELECT, INSERT ON app.interactions, app.feedback TO mnt_api")
        cur.execute("GRANT SELECT ON app.interaction_log TO mnt_api")

        for role in ("mnt_api", "chatbot_ro"):
            for table in RESTRICTED:
                cur.execute("SELECT has_any_column_privilege(%s, %s, 'SELECT')", (role, f"public.{table}"))
                if cur.fetchone()[0]:
                    raise SystemExit(f"ABORT: {role} can read {table}")
    print(f"database ready, reference date {REFERENCE_DATE}")


if __name__ == "__main__":
    main()
