"""Tests never change the live data of the application.

1. Every test gets its own transaction on the "app" pool, rolled back at the end: what the code writes (learned terms,
   preferences, interactions, feedback...) is seen by the test and then vanishes. The "query" pool stays real: it is
   read-only and rolls back by itself.
2. At the end of the session, the live tables are compared with their state at the start. Any change fails the run.
   (A real user or the harness talking to the API during the tests changes them too: run the tests alone.)
"""
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import database  # noqa: E402
from live_data import API, fingerprint  # noqa: E402

class RolledBack:
    """Same interface as a psycopg pool, one connection, one transaction for the whole test.

    Each `with connection()` is a savepoint: an error inside rolls back that block only, as a real transaction would.
    The connection is opened on first use, so tests without a database pay nothing.
    """

    def __init__(self):
        self.con = None

    @contextmanager
    def connection(self, timeout=None):
        if self.con is None:
            self.con = psycopg.connect(API, connect_timeout=3)      # the API role: same rights as in production
        self.con.execute("SAVEPOINT block")         # the first statement also opens the transaction of the test
        try:
            yield self.con
        except BaseException:
            self.con.execute("ROLLBACK TO SAVEPOINT block")
            raise
        if self.con.info.transaction_status == psycopg.pq.TransactionStatus.INERROR:
            self.con.execute("ROLLBACK TO SAVEPOINT block")     # what a COMMIT does after an error that was caught
        else:
            self.con.execute("RELEASE SAVEPOINT block")

    def close(self):
        if self.con is not None:
            self.con.rollback()
            self.con.close()


@pytest.fixture(autouse=True)
def rolled_back_app_data():
    fake = database.overrides["app"] = RolledBack()
    yield fake
    database.overrides.pop("app", None)
    fake.close()


def pytest_sessionstart(session):
    session.config.live_before = fingerprint()


def pytest_sessionfinish(session, exitstatus):
    before, after = getattr(session.config, "live_before", None), fingerprint()
    if before is None or after is None:
        return
    changed = [t for t in after if before.get(t) != after[t]]
    if changed:
        session.config.live_changed = changed
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    changed = getattr(config, "live_changed", None)
    if changed:
        terminalreporter.write_line(f"FAILED: the tests changed live application data in {', '.join(changed)}", red=True)
