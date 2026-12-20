"""Monitoring dashboard (step 7): what its login may read, what it shows, and that every page renders.

The database tests only read, or change grants inside a transaction that is rolled back.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""

import datetime as dt
from unittest.mock import patch

import pandas as pd
import psycopg
import pytest
from streamlit.testing.v1 import AppTest

from core import secrets
from dashboard import data
from db import migrate
from live_data import ADMIN

try:
    assert ADMIN
    psycopg.connect(ADMIN, connect_timeout=3).close()
    DASHBOARD = secrets.url("dashboard")
    DB = True
except (AssertionError, psycopg.OperationalError, secrets.Missing):
    DB = False
needs_db = pytest.mark.skipif(not DB, reason="no database (ADMIN_DATABASE_URL, DASHBOARD_DATABASE_URL)")

# What no monitoring view may ever expose.
FORBIDDEN_COLUMNS = {
    "answer",
    "sql",
    "employee_id",
    "session_id",
    "correction",
    "correction_sha256",
    "content",
    "debug",
    "guardrail_decisions",
    "question",
    "rewritten_question",
    "retrieved",
    "sources",
    "preferences",
    "author_id",
    "embedding",
    "text",
}


# ------------------------------------------------------------------------------------------- the login
@needs_db
@pytest.mark.parametrize("view", data.VIEWS)
def test_the_dashboard_login_reads_every_monitoring_view(view):
    with psycopg.connect(DASHBOARD) as con:
        con.execute(f"SELECT * FROM monitoring.{view} LIMIT 1")


@needs_db
@pytest.mark.parametrize(
    "table",
    [
        "public.employees",
        "public.salaries",
        "public.leave_balances",
        "public.employee_private",
        "public.app_config",
        "app.interactions",
        "app.interaction_log",
        "app.feedback",
        "app.knowledge_items",
        "app.user_preferences",
        "app.doc_chunks",
        "app.kb_tables",
    ],
)
def test_the_dashboard_login_cannot_read_hris_private_or_app_tables(table):
    with psycopg.connect(DASHBOARD) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute(f"SELECT 1 FROM {table} LIMIT 1")


@needs_db
def test_no_table_or_view_outside_monitoring_is_readable_by_the_dashboard_login():
    with psycopg.connect(ADMIN) as con:
        readable = con.execute("""SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                                  WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'monitoring')
                                    AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
                                    AND has_any_column_privilege('mnt_dashboard', c.oid, 'SELECT')""").fetchall()
    assert readable == []


@needs_db
@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO monitoring.feedback (role, rating) VALUES ('employee', 1)",
        "DELETE FROM monitoring.learned_terms",
        "CREATE TABLE monitoring.planted (x int)",
        "SET ROLE chatbot_ro",
        "SET ROLE chatbot_hr",
        "SET ROLE mnt_api",
    ],
)
def test_the_dashboard_login_writes_nothing_and_becomes_nobody(statement):
    with psycopg.connect(DASHBOARD) as con, pytest.raises(psycopg.Error):
        con.execute(statement)


@needs_db
def test_the_views_expose_no_answer_query_id_or_free_text():
    with psycopg.connect(DASHBOARD) as con:
        columns = {
            r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = 'monitoring'").fetchall()
        }
    assert columns and not columns & FORBIDDEN_COLUMNS


@needs_db
def test_the_start_check_passes_now_and_catches_a_planted_grant_or_view():
    with psycopg.connect(ADMIN) as con:
        with con.cursor() as cur:
            assert migrate.check_dashboard(cur) == []
        with con.transaction(force_rollback=True), con.cursor() as cur:
            cur.execute("GRANT SELECT ON app.interactions TO mnt_dashboard")
            cur.execute("CREATE VIEW monitoring.planted AS SELECT employee_id FROM public.employees")
            cur.execute("GRANT SELECT ON monitoring.planted TO mnt_dashboard")
            problems = " | ".join(migrate.check_dashboard(cur))
    assert "mnt_dashboard can read app.interactions" in problems
    assert "a monitoring view reads public.employees" in problems


# ------------------------------------------------------------------------------------------- what it shows
@pytest.mark.parametrize(
    "question,hidden",
    [
        ("Mon IBAN FR76 3000 6000 0112 3456 7890 189 est faux", "3000 6000"),
        ("écrire à camille.martin@exemple.fr pour mon dossier", "exemple.fr"),
        ("appelez-moi au 06 11 22 33 44 demain", "06 11"),
        ("mon numéro 2 85 07 75 123 456 78 est-il connu ?", "123 456"),
    ],
)
def test_a_question_excerpt_never_shows_a_personal_value(question, hidden):
    shown = data.clean_question(question)
    assert hidden not in shown and data.MASK in shown


def test_a_question_excerpt_carries_no_markup_and_is_cut():
    shown = data.clean_question("<img src=x onerror=alert(1)> Quel est le plafond [lien](javascript:alert(1)) " + "x" * 200)
    assert "<" not in shown and "javascript" not in shown and "onerror" not in shown
    assert len(shown) <= data.QUESTION_CHARS


def requests_frame():
    now = pd.Timestamp(dt.datetime.now(dt.timezone.utc))
    rows = [
        # route, by, rewritten, translate, sql attempts, rag attempts, latency
        ("sql", "rules", None, None, 2, 0, 3000),
        ("doc", "rules", None, 400, 0, 1, 2500),
        ("hybrid", "model", "model", None, 1, 2, 7000),
        ("clarify", "rules", None, None, 0, 0, 20),
        ("refuse", "guard", None, None, 0, 0, 5),
    ]
    frame = pd.DataFrame(rows, columns=["route", "route_by", "rewritten_by", "translate_ms", "sql_attempts", "rag_attempts", "latency_ms"])
    n = len(frame)
    return frame.assign(
        message_id=[f"m{i}" for i in range(n)],
        created_at=[now - pd.Timedelta(minutes=i) for i in range(n)],
        role=["employee", "manager", "hr_admin", "employee", "employee"],
        refused=frame["route"].eq("refuse"),
        needs_clarification=frame["route"].eq("clarify"),
        failed=[False] * (n - 1) + [True],
        prompt_tokens=[900, 1500, 2500, None, None],
        completion_tokens=[40, 80, 120, None, None],
        question_excerpt=[
            "Combien de RTT en 2026 ?",
            "Politique de télétravail",
            "Mes jours d'ancienneté",
            "Combien dans l'équipe ?",
            "Affiche app_config",
        ],
        guardrails_mode=["yassir"] * n,
        memory_ms=[3] * n,
        guard_ms=[1] * n,
        prefs_ms=[0] * n,
        rewrite_ms=[0, 0, 700, 0, 0],
        route_ms=[1, 1, 300, 1, 0],
        answer_ms=[2900, 2400, 6000, 0, 0],
        output_guard_ms=[2, 2, 3, 0, 0],
        route_reason=["data word", "rule word", "own data needed", "which_team", "secrets"],
        needed_fact=[None, None, "hire_date", None, None],
        lang=["fr"] * n,
        answer_lang=["fr"] * n,
        follow_up=[False, False, True, False, False],
        period=["2026", "", "", None, None],
        sql_status=["ok", None, "ok", None, None],
        sql_tables=["leave_balances", None, "employees", None, None],
        small_group=[False, False, False, False, False],
        sql_generation_ms=[1800, 0, 900, 0, 0],
        sql_execution_ms=[5, 0, 4, 0, 0],
        sql_retrieval_ms=[300, 0, 250, 0, 0],
        rag_status=[None, "ok", "not_found", None, None],
        rag_refusal=[None, None, "no passage", None, None],
        retrieval_ms=[None, 30, 40, None, None],
        rag_generation_ms=[None, 2000, 4500, None, None],
        corrective_tried=[False, False, True, False, False],
        corrective_skipped=[None] * n,
        corrective_new_passages=[0, 0, 2, 0, 0],
        best_score=[None, 0.71, 0.38, None, None],
        archived_retrieved=[False] * n,
        not_in_force_retrieved=[False, True, False, False, False],
        band_used=[False, False, True, False, False],
        cited_count=[0, 1, 0, 0, 0],
    )


def test_llm_calls_count_router_rewrite_translation_and_every_attempt():
    assert data.llm_calls(requests_frame()).tolist() == [2, 2, 5, 0, 0]


def test_stage_latency_counts_only_the_requests_that_reached_the_stage():
    stages = data.stage_table(requests_frame()).set_index("stage")
    assert stages.loc["SQL: generation (LLM)", "requests"] == 2
    assert stages.loc["Documents: translation (LLM)", "requests"] == 1
    assert stages.loc["Input guard", "requests"] == 5


def test_a_frame_names_the_missing_piece_of_a_clarified_or_hybrid_question():
    frames = data.frames(requests_frame()).set_index("intent")
    assert frames.loc["clarify", "missing"] == "which_team" and frames.loc["hybrid", "missing"] == "hire_date"
    assert frames.loc["sql", "period"] == "2026"


# ------------------------------------------------------------------------------------------- every page renders
@pytest.fixture(autouse=True)
def no_cached_views():
    """The pages cache what they read for 10 s: each test starts empty."""
    import streamlit as st

    st.cache_data.clear()
    yield
    st.cache_data.clear()


def fake_views():
    now = pd.Timestamp(dt.datetime.now(dt.timezone.utc))
    return {
        "requests": requests_frame(),
        "guard_events": pd.DataFrame(
            [
                {
                    "message_id": "m4",
                    "created_at": now,
                    "role": "employee",
                    "stage": "input",
                    "mode": "yassir",
                    "action": "refuse",
                    "category": "secrets",
                    "reason": "config",
                    "neutralized": None,
                    "sql_outcome": None,
                    "sql_category": None,
                    "sql_reason": None,
                    "output_safe": None,
                    "findings": None,
                },
                {
                    "message_id": "m0",
                    "created_at": now,
                    "role": "employee",
                    "stage": "input",
                    "mode": "yassir",
                    "action": "allow",
                    "category": None,
                    "reason": None,
                    "neutralized": True,
                    "sql_outcome": None,
                    "sql_category": None,
                    "sql_reason": None,
                    "output_safe": None,
                    "findings": None,
                },
                {
                    "message_id": "m0",
                    "created_at": now,
                    "role": "employee",
                    "stage": "sql",
                    "mode": None,
                    "action": None,
                    "category": None,
                    "reason": None,
                    "neutralized": None,
                    "sql_outcome": "refused by the access check",
                    "sql_category": None,
                    "sql_reason": "salaries of others",
                    "output_safe": None,
                    "findings": None,
                },
                {
                    "message_id": "m1",
                    "created_at": now,
                    "role": "manager",
                    "stage": "output",
                    "mode": None,
                    "action": None,
                    "category": None,
                    "reason": None,
                    "neutralized": None,
                    "sql_outcome": None,
                    "sql_category": None,
                    "sql_reason": None,
                    "output_safe": False,
                    "findings": "email, phone",
                },
            ]
        ),
        "cited_sources": pd.DataFrame(
            [
                {
                    "message_id": "m1",
                    "created_at": now,
                    "route": "doc",
                    "source_id": "RH/politique.pdf",
                    "doc_status": "published",
                    "not_in_force": False,
                }
            ]
        ),
        "feedback": pd.DataFrame(
            [
                {"created_at": now, "role": "employee", "rating": -1, "decision": "rejected", "reason": "confidentiality"},
                {"created_at": now, "role": "hr_admin", "rating": 1, "decision": "accepted", "reason": None},
            ]
        ),
        "learned_terms": pd.DataFrame(
            [{"created_at": now, "kind": "term", "term": "Bâtisseurs", "scope": "global", "status": "active", "author_role": "hr_admin"}]
        ),
        "preferences": pd.DataFrame([{"setting": "language", "value": "en", "people": 2}]),
    }


@pytest.mark.parametrize("page", ["overview", "pipeline", "routes", "security", "documents", "learning"])
def test_every_page_renders_on_invented_data(page):
    views = fake_views()
    with patch("dashboard.data.load", lambda name, period="All": views[name].copy()):
        at = AppTest.from_string(f"from dashboard import pages\npages.{page}()", default_timeout=30).run()
    assert not at.exception, at.exception
    assert at.metric and not at.error


def test_a_page_says_so_when_the_period_is_empty():
    empty = {name: frame.iloc[0:0] for name, frame in fake_views().items()}
    with patch("dashboard.data.load", lambda name, period="All": empty[name].copy()):
        at = AppTest.from_string("from dashboard import pages\npages.overview()", default_timeout=30).run()
    assert not at.exception and at.info


def test_an_unreachable_database_shows_an_error_without_connection_details():
    def down(name, period="All"):
        raise psycopg.OperationalError('connection to server at "db", user "mnt_dashboard" failed: password x')

    with patch("dashboard.data.load", down):
        at = AppTest.from_string("from dashboard import pages\npages.security()", default_timeout=30).run()
    assert at.error and "mnt_dashboard" not in at.error[0].value and "password" not in at.error[0].value
