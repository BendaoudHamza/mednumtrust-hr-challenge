"""Connection pools, opened on first use. Both log in as mnt_api.

"query" is separate because it runs generated SQL, after switching to the chatbot_ro role.
"""
import os
from contextlib import contextmanager
from functools import lru_cache

from psycopg_pool import ConnectionPool

DEFAULT_URL = "postgresql://mnt_api:local_api@127.0.0.1:5433/mednumtrust"


# Tests put a pool here that keeps everything in one transaction, rolled back after each test (tests/conftest.py).
overrides = {}


def pool(name):
    assert name in ("app", "query")
    return overrides.get(name) or _pool(name)


@lru_cache(maxsize=None)
def _pool(name):
    return ConnectionPool(os.getenv("API_DATABASE_URL", DEFAULT_URL), name=name, min_size=1, max_size=8, open=True,
                          timeout=5, check=ConnectionPool.check_connection)


@contextmanager
def reader(employee_id, role, timeout="3s"):
    """One read-only transaction as chatbot_ro, with the identity that row-level security reads.

    The settings come first, as mnt_api: chatbot_ro is not allowed to call set_config.
    """
    with pool("query").connection() as con, con.transaction(force_rollback=True):
        con.execute("SET TRANSACTION READ ONLY")
        con.execute("SELECT set_config('app.employee_id', %s, true), set_config('app.role', %s, true), "
                    "set_config('statement_timeout', %s, true)", (str(int(employee_id)), role, timeout))
        con.execute("SET LOCAL ROLE chatbot_ro")
        yield con
