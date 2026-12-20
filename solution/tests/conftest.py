"""Tests never change the live data of the application.

1. Every test gets its own transaction on the "app" pool, rolled back at the end: what the code writes (learned terms,
   preferences, interactions, feedback...) is seen by the test and then vanishes. The "query" pool stays real: it is
   read-only and rolls back by itself.
2. At the end of the session, the live tables are compared with their state at the start. Any change fails the run.
   (A real user or the harness talking to the API during the tests changes them too: run the tests alone.)
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import database  # noqa: E402
from live_data import RolledBack, fingerprint  # noqa: E402


@pytest.fixture(autouse=True)
def rolled_back_app_data():
    fake = database.overrides["app"] = RolledBack()
    yield fake
    database.overrides.pop("app", None)
    fake.close()


def pytest_configure(config):
    """No failure prints a real value (Yassir's RLS review, finding 7). The modules that can see real HR rows are not
    rewritten (PYTEST_DONT_REWRITE, checked by test_no_value_printed.py), and tracebacks are short: no function
    arguments, no locals. "--tb=long" or "-l" on the command line still win, for a deliberate local debug."""
    if config.option.tbstyle == "auto":
        config.option.tbstyle = "short"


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
