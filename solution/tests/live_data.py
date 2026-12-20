"""The live tables of the application, and their fingerprint: see conftest.py."""

import os
from contextlib import contextmanager

import psycopg

from core import secrets

# No default: host, port and password come from the environment (core/secrets.py). Unset: the database tests skip.
ADMIN = os.getenv("ADMIN_DATABASE_URL", "")
# Written by the running application. Built tables (kb_*, doc_chunks) are rebuilt by their own commands, never by a test.
LIVE = ("app.interactions", "app.feedback", "app.knowledge_items", "app.user_preferences", "app.doc_chunks")


def fingerprint():
    """{table: (rows, md5 of all rows)} for the live tables that exist, or None without a database."""
    try:
        assert ADMIN
        con = psycopg.connect(ADMIN, connect_timeout=3)
    except (AssertionError, psycopg.OperationalError):
        return None
    with con:
        out = {}
        for table in LIVE:
            if con.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0]:
                out[table] = con.execute(
                    f"SELECT count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM {table} t"
                ).fetchone()
        return out


class RolledBack:
    """Same interface as a psycopg pool, one connection, one transaction for the whole test.

    Each `with connection()` is a savepoint: an error inside rolls back that block only, as a real transaction would.
    The connection is opened on first use, so tests without a database pay nothing.
    """

    def __init__(self, url=None):
        self.con, self.url = None, url

    @contextmanager
    def connection(self, timeout=None):
        if self.con is None:
            self.con = psycopg.connect(
                self.url or secrets.url("api"), connect_timeout=3
            )  # the API role by default: same rights as in production
        self.con.execute("SAVEPOINT block")  # the first statement also opens the transaction of the test
        try:
            yield self.con
        except BaseException:
            self.con.execute("ROLLBACK TO SAVEPOINT block")
            raise
        if self.con.info.transaction_status == psycopg.pq.TransactionStatus.INERROR:
            self.con.execute("ROLLBACK TO SAVEPOINT block")  # what a COMMIT does after an error that was caught
        else:
            self.con.execute("RELEASE SAVEPOINT block")

    def close(self):
        if self.con is not None:
            self.con.rollback()
            self.con.close()
