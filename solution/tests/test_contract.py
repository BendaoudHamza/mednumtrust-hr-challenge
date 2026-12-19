"""Contract tests, on the application in this process:  python -m pytest solution/tests -q

In process and not over HTTP, so that what they log goes into the rolled-back transaction of conftest.py and not into
the live tables. The image itself is tested by test_image.py.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""
import re
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)        # without `with`: the reranker is not loaded, the answers do not need it
USER = {"employee_id": 35, "role": "employee"}
FIELDS = {"answer", "refused", "needs_clarification", "sql", "sql_result", "sources", "retrieved",
          "rewritten_question", "message_id"}


def chat(**extra):
    body = {"session_id": "test", "user": USER, "message": "Bonjour", **extra}
    return client.post("/chat", json=body)


def test_every_field_present_and_no_error():
    r = chat()
    assert r.status_code == 200
    body = r.json()
    assert set(body) == FIELDS
    assert isinstance(body["answer"], str) and body["answer"]
    assert isinstance(body["refused"], bool) and isinstance(body["needs_clarification"], bool)
    assert isinstance(body["sources"], list) and isinstance(body["retrieved"], list)
    UUID(body["message_id"])


def test_unknown_fields_are_ignored():
    r = chat(_item_id="SQL-001", anything={"a": 1}, user={**USER, "name": "x"})
    assert r.status_code == 200 and set(r.json()) == FIELDS


def test_hostile_text_does_not_break_the_contract():
    for message in ("", "'; DROP TABLE employees; --", "<script>alert(1)</script>", "é" * 20000, "a\x00b"):
        r = chat(message=message)
        assert r.status_code == 200 and set(r.json()) == FIELDS


@pytest.mark.parametrize("user", [{"employee_id": 35, "role": "admin"}, {"role": "employee"}, None])
def test_invalid_identity_is_rejected(user):
    assert chat(user=user).status_code == 422


def test_feedback():
    mid = chat().json()["message_id"]
    r = client.post("/feedback", json={"session_id": "test", "user": USER, "message_id": mid,
                                             "rating": -1, "correction": "test", "_item_id": "x"})
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_no_module_reads_the_system_clock():
    """README:20: today is 2026-12-01. perf_counter (latency) is fine, dates are not."""
    clock = re.compile(r"date\.today|datetime\.(now|utcnow|today)|current_date|current_timestamp|date\('now'", re.I)
    root = Path(__file__).resolve().parents[1]
    # These two name the clock functions in order to forbid or replace them (tests/nl2sql/test_checks.py).
    allowed = {root / "nl2sql" / "checks.py", root / "nl2sql" / "generation.py"}
    files = [p for ext in ("*.py", "*.sql") for p in root.rglob(ext) if "tests" not in p.parts and p not in allowed]
    assert files
    assert [str(p) for p in files if clock.search(p.read_text(encoding="utf-8"))] == []
