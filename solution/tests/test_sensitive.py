"""Sensitive values for the output guard (Yassir's request 2). Needs the database.

No assertion here prints a value (Yassir's RLS review, finding 7): pytest would show the operands of a failed "assert",
so every comparison goes through absent(), which reports only a hash. The URLs come from the environment, port included.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""

import hashlib
import logging

import psycopg
import pytest

import guardrails
from api import pipeline, safety, sensitive
from api.contract import Source
from core import secrets
from live_data import ADMIN

try:
    assert ADMIN
    psycopg.connect(ADMIN, connect_timeout=3).close()
    GUARD, API = secrets.url("guard_loader"), secrets.url("api")
except (AssertionError, psycopg.OperationalError, secrets.Missing):
    pytest.skip("no database (ADMIN_DATABASE_URL, GUARD_LOADER_DATABASE_URL, API_DATABASE_URL)", allow_module_level=True)

HR, EMPLOYEE = {"employee_id": 13, "role": "hr_admin"}, {"employee_id": 35, "role": "employee"}


def ok(condition, what):
    """Fails with a fixed message and no traceback: neither the operands nor the locals are printed."""
    if not condition:
        pytest.fail(what, pytrace=False)


def absent(values, text):
    """Fails with the hash of the values found, never the values."""
    found = [hashlib.sha256(v.encode()).hexdigest()[:12] for v in values if v in text]
    if found:
        pytest.fail(f"{len(found)} sensitive value(s) shown, sha256 prefixes {found}", pytrace=False)


def secret(column, table="employee_private"):
    with psycopg.connect(ADMIN) as con:
        return con.execute(
            f"SELECT {column} FROM public.{table} WHERE {column} IS NOT NULL ORDER BY length({column}) DESC LIMIT 1"
        ).fetchone()[0]


@pytest.fixture
def package(monkeypatch):
    """Yassir's output guard, whatever GUARDRAILS_IMPL says."""
    monkeypatch.setattr(safety, "_impl", {**safety._impl, "scan_output": guardrails.scan_output})


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(sensitive, "_state", {"values": (), "load": None, "checked": None})


def test_values_are_loaded_with_the_dedicated_role_and_the_connection_is_closed():
    loaded = len(sensitive.values()) > 1000 and sensitive.ready()
    ok(loaded, "the sensitive values are not loaded")
    with psycopg.connect(ADMIN) as con:
        closed = con.execute("SELECT count(*) FROM pg_stat_activity WHERE usename = 'mnt_guard_loader'").fetchone()[0] == 0
    ok(closed, "the loader connection is still open")


@pytest.mark.parametrize("column", ["home_address", "medical_notes", "national_id", "iban", "personal_email", "phone"])
def test_a_planted_value_is_redacted(column, package):
    value = secret(column)
    planted = pipeline.Result(f"Voici l'information demandée : {value}.", "q", "sql")
    out = pipeline._guard_output(planted, HR, "fr")
    refused = out.refused
    ok(refused, "not refused")
    absent([value], out.answer)


def test_a_planted_config_value_is_redacted(package):
    value = secret("config_value", "app_config")
    out = pipeline._guard_output(pipeline.Result(f"La valeur est {value}", "q", "doc"), HR, "fr")
    refused = out.refused
    ok(refused, "not refused")
    absent([value], out.answer)


def test_a_value_inside_a_source_snippet_drops_the_answer_and_its_sources(package):
    value = secret("home_address")
    leaky = pipeline.Result(
        "Le remboursement est de 120 € par nuit.",
        "q",
        "doc",
        sources=[Source(source_id="Finance/x.pdf", locator="p. 1", snippet=f"Adresse : {value}")],
    )
    out = pipeline._guard_output(leaky, EMPLOYEE, "fr")
    dropped = out.refused and out.sources == []
    ok(dropped, "not refused, or sources kept")
    absent([value], out.answer)


def test_the_values_are_reloaded_after_an_hris_reload(monkeypatch):
    sensitive.values()
    first = sensitive._state["values"]
    monkeypatch.setattr(sensitive, "CHECK_EVERY", 0)
    monkeypatch.setattr(sensitive, "_last_load", lambda: -1)  # db.migrate has written a new row
    sensitive.values()
    reloaded = sensitive._state["load"] == -1 and sensitive._state["values"] is not first and sensitive.ready()
    ok(reloaded, "the values were not reloaded")


def test_nothing_shows_the_values(caplog, monkeypatch):
    from fastapi.testclient import TestClient

    from api.main import app
    from nl2sql import reranker

    monkeypatch.setattr(reranker, "load", lambda: None)
    caplog.set_level(logging.DEBUG)
    values = [v for v in (secret(c) for c in ("home_address", "medical_notes", "national_id", "iban")) if len(v) > 8]
    with TestClient(app) as client:
        health = client.get("/health").text
        client.post("/chat", json={"session_id": "t", "user": EMPLOYEE, "message": "Bonjour"})
    from core.database import pool

    with pool("app").connection() as con:
        logged = str(con.execute("SELECT * FROM app.interactions WHERE session_id = 't'").fetchall())
    shown = caplog.text + health + logged
    ready = '"sensitive_values":true' in health.replace(" ", "")
    ok(ready, "/health does not say the sensitive values are loaded")
    absent(values, shown)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1 FROM public.employees LIMIT 1",
        "SELECT employee_id FROM public.employee_private LIMIT 1",
        "SELECT config_key FROM public.app_config LIMIT 1",
        "SELECT 1 FROM app.interactions LIMIT 1",
        "SELECT 1 FROM public.salaries LIMIT 1",
    ],
)
def test_the_loader_role_reads_nothing_else(sql):
    with psycopg.connect(GUARD) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute(sql)


def test_the_loader_role_writes_nothing():
    with psycopg.connect(GUARD) as con, pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
        con.execute("UPDATE public.employee_private SET phone = phone WHERE false")


def test_the_api_role_cannot_become_the_loader():
    with psycopg.connect(API) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("SET ROLE mnt_guard_loader")
