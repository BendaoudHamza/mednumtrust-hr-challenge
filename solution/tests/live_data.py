"""The live tables of the application, and their fingerprint: see conftest.py."""
import os

import psycopg

from core import database

ADMIN = os.getenv("ADMIN_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5433/mednumtrust")
API = os.getenv("API_DATABASE_URL", database.DEFAULT_URL)
# Written by the running application. Built tables (kb_*, doc_chunks) are rebuilt by their own commands, never by a test.
LIVE = ("app.interactions", "app.feedback", "app.knowledge_items", "app.user_preferences", "app.doc_chunks")


def fingerprint():
    """{table: (rows, md5 of all rows)} for the live tables that exist, or None without a database."""
    try:
        con = psycopg.connect(ADMIN, connect_timeout=3)
    except psycopg.OperationalError:
        return None
    with con:
        out = {}
        for table in LIVE:
            if con.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0]:
                out[table] = con.execute(f"SELECT count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) "
                                         f"FROM {table} t").fetchone()
        return out
