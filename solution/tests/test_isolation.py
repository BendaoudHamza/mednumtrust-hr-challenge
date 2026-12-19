"""The rolled-back transaction of conftest.py really isolates the tests. The session check is in conftest.py too.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""
import psycopg
import pytest

from live_data import ADMIN, LIVE, fingerprint
from core.database import pool

try:
    psycopg.connect(ADMIN, connect_timeout=3).close()
except psycopg.OperationalError:
    pytest.skip("no database", allow_module_level=True)

NOBODY = 900099


def test_writes_of_a_test_are_invisible_outside_it():
    with pool("app").connection() as con:
        con.execute("INSERT INTO app.user_preferences (employee_id, preferences) VALUES (%s, '{\"language\": \"en\"}')", (NOBODY,))
        assert con.execute("SELECT count(*) FROM app.user_preferences WHERE employee_id = %s", (NOBODY,)).fetchone()[0] == 1
    with psycopg.connect(ADMIN) as other:
        assert other.execute("SELECT count(*) FROM app.user_preferences WHERE employee_id = %s", (NOBODY,)).fetchone()[0] == 0


def test_an_error_rolls_back_its_block_only():
    with pytest.raises(psycopg.errors.UniqueViolation), pool("app").connection() as con:
        for _ in range(2):
            con.execute("INSERT INTO app.user_preferences (employee_id, preferences) VALUES (%s, '{}')", (NOBODY,))
    with pool("app").connection() as con:       # the transaction is still usable
        assert con.execute("SELECT count(*) FROM app.user_preferences WHERE employee_id = %s", (NOBODY,)).fetchone()[0] == 0


def test_the_live_tables_are_watched():
    watched = fingerprint()
    assert {"app.interactions", "app.feedback", "app.knowledge_items", "app.user_preferences"} <= set(watched) <= set(LIVE)
