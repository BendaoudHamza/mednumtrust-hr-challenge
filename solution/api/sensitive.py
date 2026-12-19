"""Values that must never leave, for the output guard: read once with a dedicated role, kept in this process only.

Never logged (only their number), never in a prompt, in /health, in the monitoring tables or in a request to anybody.
Read again when db.migrate has reloaded the HRIS since (app.hris_loads), at most once per CHECK_EVERY seconds.
"""
import logging
import os
import threading
import time

import psycopg

from core.database import pool

log = logging.getLogger("uvicorn.error")
URL = os.getenv("GUARD_LOADER_DATABASE_URL", "postgresql://mnt_guard_loader:local_guard@127.0.0.1:5433/mednumtrust")
CHECK_EVERY = 60        # seconds
QUERIES = ("SELECT national_id, iban, personal_email, phone, home_address, medical_notes FROM public.employee_private",
           "SELECT config_value FROM public.app_config")
_state = {"values": (), "load": None, "checked": None}
_lock = threading.Lock()


def _last_load():
    with pool("app").connection() as con:
        return con.execute("SELECT max(load_id) FROM app.hris_loads").fetchone()[0]


def load():
    """Reads the values. The connection is closed before this function returns."""
    marker = _last_load()
    with psycopg.connect(URL, connect_timeout=5) as con:
        rows = [r for query in QUERIES for r in con.execute(query).fetchall()]
    values = tuple(sorted({str(v).strip() for r in rows for v in r if v is not None and str(v).strip()}))
    _state.update(values=values, load=marker)
    log.info("sensitive values loaded for the output guard: %d", len(values))


def values():
    """The values as one tuple (always the same object between reloads: the output guard caches its index on it)."""
    now = time.monotonic()
    if _state["checked"] is None or now - _state["checked"] >= CHECK_EVERY:
        with _lock:
            if _state["checked"] is None or now - _state["checked"] >= CHECK_EVERY:
                _state["checked"] = now
                try:
                    if not _state["values"] or _last_load() != _state["load"]:
                        load()
                except Exception as exc:        # the patterns of the output guard still apply; tried again later
                    log.error("sensitive values not loaded: %s", type(exc).__name__)
    return _state["values"]


def ready():
    return bool(_state["values"])
