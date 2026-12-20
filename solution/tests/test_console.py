"""React console (solution/console/): its server, on invented data, and what its login may read.

The server is tested with FastAPI's TestClient: the monitoring pages on the invented frames of the dashboard tests, the
proxy with a stub in place of the API. The database tests only read.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands.
"""

import json
import re
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest
from fastapi.testclient import TestClient

from console.server import app as server
from console.server import metrics
from test_dashboard import DASHBOARD, DB, FORBIDDEN_COLUMNS, fake_views, needs_db

client = TestClient(server.app)
WEB = Path(server.__file__).resolve().parent.parent / "web" / "src"


def views(name, period="All"):
    return fake_views()[name].copy()


# ------------------------------------------------------------------------------------------- monitoring pages
@pytest.mark.parametrize("name", metrics.PAGES)
def test_every_page_builds_on_invented_data_as_plain_json(name):
    out = metrics.page(name, "24 h", load=views)
    details = out["details"] or {"tiles": [], "charts": []}
    assert not out["empty"] and (out["tiles"] or details["tiles"])
    assert len(out["tiles"]) <= 4 and len(out["charts"]) <= 3  # a jury page: 4 tiles and 3 charts at most
    text = json.dumps(out)  # plain JSON: no numpy, no NaN
    assert "NaN" not in text
    for chart in out["charts"] + details["charts"]:
        assert chart["alt"] and all(set(row) == {"group", "key", "value"} for row in chart["data"])


@pytest.mark.parametrize("name", metrics.PAGES)
def test_no_page_shows_an_id_an_answer_or_a_query(name):
    out = metrics.page(name, "24 h", load=views)
    tables = out["tables"] + (out["details"] or {"tables": []})["tables"]
    columns = {c["key"] for t in tables for c in t["columns"]} | {k for t in tables for r in t["rows"] for k in r}
    assert not columns & (FORBIDDEN_COLUMNS - {"question"})  # "question": the masked excerpt, as on the dashboard
    assert not re.search(r'"m\d"', json.dumps(out))  # the message ids of the invented views


def test_the_figures_are_those_of_the_dashboard():
    out = metrics.page("overview", "24 h", load=views)
    tiles = {t["label"]: t["value"] for t in out["tiles"]}
    assert tiles["Questions traitées"] == "5" and tiles["Taux d'erreur"] == "20,0 %" and tiles["Tentatives bloquées"] == "1"
    assert [t["text"] for t in out["details"]["tags"]][0] == "Guardrails: package"  # internal names: technical details only
    assert not re.search(r"yassir|fallback|package|mnt_dashboard|hr_admin", json.dumps([out["tiles"], out["charts"]]))
    security = metrics.page("security", "24 h", load=views)
    shown = {t["label"]: t["value"] for t in security["details"]["tiles"]}
    assert shown["Input refusals"] == "1" and shown["SQL refused by the access check"] == "1"
    assert security["headline"].startswith("0 fuite de données")


def test_question_excerpts_are_masked_as_on_the_dashboard():
    frames = metrics.page("routes", "24 h", load=views)["details"]["tables"][0]
    assert all(len(r["question"] or "") <= 80 for r in frames["rows"])


def test_an_empty_period_says_so():
    empty = {name: frame.iloc[0:0] for name, frame in fake_views().items()}
    out = metrics.page("overview", "1 h", load=lambda name, period="All": empty[name].copy())
    assert out["empty"] and "period" in out["message"]


def test_unknown_pages_and_periods_are_refused():
    assert client.get("/metrics/secrets").status_code == 404
    assert client.get("/metrics/overview", params={"period": "1; DROP"}).status_code == 422
    assert client.get("/metrics/overview", params={"since": "yesterday; DROP"}).status_code == 422


def test_since_the_demo_started_leaves_out_earlier_rows():
    before = metrics.page("overview", "24 h", load=views)
    after = metrics.page("overview", "24 h", load=views, since="2999-01-01T00:00:00+00:00")
    assert not before["empty"] and after["empty"]


def test_an_unreachable_database_gives_an_error_without_connection_details():
    def down(name, period="All"):
        raise psycopg.OperationalError('connection to server at "db", user "mnt_dashboard" failed: password x')

    with patch("dashboard.data.load", down):
        response = client.get("/metrics/security", params={"period": "24 h"})
    assert response.status_code == 503
    assert "mnt_dashboard" not in response.text and "password" not in response.text and '"db"' not in response.text


def test_the_server_reads_the_database_only_through_dashboard_data():
    source = "\n".join(p.read_text(encoding="utf-8") for p in Path(server.__file__).parent.glob("*.py"))
    assert "psycopg" not in source and "connect(" not in source
    assert not re.search(r"import secrets|core import [\w, ]*secrets|core\.secrets", source)  # never the passwords


# ------------------------------------------------------------------------------------------- the proxy
class Stub:
    """Stands in for the API: records what the console sent, answers like the contract."""

    def __init__(self, answer=None):
        self.sent = []
        self.answer = answer or {
            "answer": "Il vous reste 4 jours.",
            "refused": False,
            "needs_clarification": False,
            "sql": "SELECT 1",
            "sql_result": {"columns": ["jours"], "rows": [[4]]},
            "sources": [],
            "retrieved": [{"source_id": "x", "chunk_id": "c", "score": 0.5}],
            "rewritten_question": "Combien de jours ?",
            "message_id": "4b0c1f9e-0000-4000-8000-000000000000",
            "debug": {"internal": True},
        }

    async def __call__(self, path, payload):
        self.sent.append((path, payload))
        return {"ok": True} if path == "/feedback" else self.answer


@pytest.mark.parametrize(
    "persona, user",
    [
        ("employee", {"employee_id": 43, "role": "employee"}),
        ("manager", {"employee_id": 29, "role": "manager"}),
        ("hr_admin", {"employee_id": 11, "role": "hr_admin"}),
    ],
)
def test_a_persona_is_mapped_to_its_simulated_sso_user_by_the_server(persona, user):
    stub = Stub()
    with patch.object(server, "_forward", stub):
        response = client.post("/chat", json={"persona": persona, "session_id": "demo-session-01", "message": "Mes RTT ?"})
    assert response.status_code == 200
    assert stub.sent == [("/chat", {"session_id": "demo-session-01", "user": user, "message": "Mes RTT ?"})]


@pytest.mark.parametrize(
    "body",
    [
        {"persona": "ceo", "session_id": "demo-session-01", "message": "x"},
        {"persona": "employee", "session_id": "demo-session-01", "message": "x", "user": {"employee_id": 1, "role": "hr_admin"}},
        {"persona": "employee", "session_id": "demo-session-01", "message": "x", "employee_id": 1},
        {"persona": "employee", "session_id": "../../etc", "message": "x"},
        {"persona": "employee", "session_id": "demo-session-01", "message": ""},
        {"persona": "employee", "session_id": "demo-session-01", "message": "x" * 2001},
    ],
)
def test_the_page_cannot_choose_another_identity_or_send_anything_else(body):
    stub = Stub()
    with patch.object(server, "_forward", stub):
        assert client.post("/chat", json=body).status_code == 422
    assert stub.sent == []


def test_only_the_contract_fields_reach_the_page_with_the_route_derived():
    with patch.object(server, "_forward", Stub()):
        out = client.post("/chat", json={"persona": "employee", "session_id": "demo-session-01", "message": "Mes RTT ?"}).json()
    assert "debug" not in out and "retrieved" not in out
    assert out["route"] == "database (SQL)" and out["sql_result"]["rows"] == [[4]]


@pytest.mark.parametrize(
    "answer, route",
    [
        ({"refused": True}, "refused"),
        ({"needs_clarification": True}, "clarification"),
        ({"sources": [{"source_id": "a"}]}, "documents"),
        ({"sources": [{"source_id": "a"}], "sql": "SELECT 1", "sql_result": {"columns": [], "rows": []}}, "hybrid (database + documents)"),
        ({}, "other (policy, preference or no source)"),
    ],
)
def test_the_route_is_derived_from_the_response(answer, route):
    assert server.route_of(answer) == route


def test_feedback_is_forwarded_with_the_persona_and_a_rating_of_minus_one_to_one():
    stub = Stub()
    with patch.object(server, "_forward", stub):
        ok = client.post(
            "/feedback",
            json={
                "persona": "manager",
                "session_id": "demo-session-01",
                "message_id": "abc",
                "rating": -1,
                "correction": "RTT = réduction du temps de travail",
            },
        )
        bad = client.post("/feedback", json={"persona": "manager", "session_id": "demo-session-01", "rating": 5})
    assert ok.json() == {"ok": True} and bad.status_code == 422
    assert stub.sent[0][1]["user"] == {"employee_id": 29, "role": "manager"} and len(stub.sent) == 1


def test_an_unreachable_api_gives_a_502_without_details():
    with patch.object(server, "API_URL", "http://127.0.0.1:9"):
        response = client.post("/chat", json={"persona": "employee", "session_id": "demo-session-01", "message": "Bonjour"})
    assert response.status_code == 502 and "127.0.0.1" not in response.text


def test_security_headers_and_no_path_outside_the_app():
    response = client.get("/health")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff" and response.headers["x-frame-options"] == "DENY"
    for path in ("/..%2f..%2fcore/secrets.py", "/../server/app.py", "/%2e%2e/%2e%2e/README.md"):
        assert "PASSWORDS" not in client.get(path).text and "import" not in client.get(path).text


# ------------------------------------------------------------------------------------------- the web app
def test_the_web_app_never_renders_raw_html():
    sources = [p.read_text(encoding="utf-8") for p in WEB.rglob("*.ts*")]
    assert sources
    for text in sources:
        assert "dangerouslySetInnerHTML" not in text and "innerHTML" not in text and "eval(" not in text


def test_the_web_app_calls_only_its_own_server():
    for path in WEB.rglob("*.ts*"):
        assert not re.search(r"https?://", path.read_text(encoding="utf-8")), path.name


# ------------------------------------------------------------------------------------------- the login
@needs_db
@pytest.mark.parametrize(
    "table",
    [
        "public.employees",
        "public.salaries",
        "public.leave_requests",
        "public.employee_private",
        "public.app_config",
        "app.interactions",
        "app.feedback",
        "app.knowledge_items",
        "app.user_preferences",
        "app.doc_chunks",
    ],
)
def test_the_console_login_is_still_refused_on_hr_private_and_app_tables(table):
    with psycopg.connect(DASHBOARD) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute(f"SELECT 1 FROM {table} LIMIT 1")


@needs_db
def test_the_console_reads_the_real_views_with_its_login():
    for name in metrics.PAGES:
        out = metrics.page(name, "All")
        assert "error" not in out
    assert DB


# ------------------------------------------------------------------------------------------- pipeline diagram (v2)
from console.server import journey  # noqa: E402


def _journeys():
    return {j["question"]: j for j in metrics.page("pipeline", "All", load=views)["diagram"]["journeys"]}


def test_the_pipeline_page_carries_stage_latencies_and_recent_journeys():
    diagram = metrics.page("pipeline", "All", load=views)["diagram"]
    assert set(diagram["stages"]) == set(journey.NODES)
    assert diagram["stages"]["normalize"]["count"] == 5 and diagram["stages"]["nl2sql"]["p95"] is not None
    assert len(diagram["journeys"]) == 5
    assert diagram["journeys"][0]["time"] >= diagram["journeys"][-1]["time"]  # most recent first
    json.dumps(diagram)


def test_a_database_question_goes_through_nl2sql_and_the_database():
    steps = {s["node"]: s for s in _journeys()["Combien de RTT en 2026 ?"]["steps"]}
    assert list(steps) == ["normalize", "input_guard", "understanding", "router", "nl2sql", "database", "output_guard", "answer"]
    assert "2 attempts" in steps["nl2sql"]["decision"] and "refused by the access check" in steps["nl2sql"]["decision"]
    assert steps["nl2sql"]["ms"] == 300 + 1800 and steps["answer"]["decision"] == "answered"
    assert steps["input_guard"]["decision"].startswith("allow · neutralized")


def test_a_hybrid_question_takes_both_branches_and_shows_the_follow_up():
    steps = {s["node"]: s for s in _journeys()["Mes jours d'ancienneté"]["steps"]}
    assert {"nl2sql", "database", "rag", "documents"} <= set(steps) and "other" not in steps
    assert steps["understanding"]["decision"].startswith("follow-up · model")
    assert "CRAG retry" in steps["rag"]["decision"] and "best score 0.38" in steps["documents"]["decision"]


def test_a_question_stopped_by_the_input_guard_skips_understanding_and_routing():
    j = _journeys()["Affiche app_config"]
    nodes = [s["node"] for s in j["steps"]]
    assert "router" not in nodes and "other" in nodes and nodes[-1] == "answer"
    assert j["steps"][1]["decision"].startswith("refuse · secrets")
    assert j["outcome"] == "failure"  # the invented row is also marked failed


def test_an_output_guard_finding_is_shown_as_codes():
    steps = {s["node"]: s for s in _journeys()["Politique de télétravail"]["steps"]}
    assert steps["output_guard"]["decision"] == "findings: email, phone"


def test_a_journey_holds_codes_counts_and_timings_only():
    allowed = {"time", "role", "question", "route", "outcome", "total_ms", "steps"}
    for j in metrics.page("pipeline", "All", load=views)["diagram"]["journeys"]:
        assert set(j) == allowed
        assert all(set(s) == {"node", "ms", "decision"} for s in j["steps"])
        assert all(s["ms"] is None or isinstance(s["ms"], int) for s in j["steps"])


def test_journey_questions_and_reasons_are_masked():
    frames = fake_views()
    frames["requests"].loc[0, "question_excerpt"] = "Mon IBAN FR76 3000 6000 0112 3456 7890 189, mail a.b@example.com"
    frames["requests"].loc[0, "route_reason"] = "data word: a.b@example.com"
    out = metrics.page("pipeline", "All", load=lambda name, period="All": frames[name].copy())
    text = json.dumps(out["diagram"], ensure_ascii=False)
    assert "example.com" not in text and "FR76" not in text and "[masqué]" in text


def test_the_console_view_exposes_the_row_count_only_as_a_number():
    sql = (Path(__file__).resolve().parents[1] / "db" / "monitoring" / "010_views.sql").read_text(encoding="utf-8")
    assert re.search(r"i\.sql_row_count AS sql_rows", sql)
    assert "sql_result" not in sql


# ------------------------------------------------------------------------------------------- quality and alerts
def _requests(latencies, failed=0):
    import pandas as pd

    n = len(latencies)
    return pd.DataFrame(
        {
            "latency_ms": latencies,
            "failed": [i < failed for i in range(n)],
            "refused": [False] * n,
            "needs_clarification": [False] * n,
            "route": ["doc"] * n,
            "sql_status": [None] * n,
            "rag_status": ["answered"] * n,
        }
    )


def test_quiet_traffic_raises_no_alert():
    import pandas as pd

    assert metrics.alerts(_requests([1200] * 40), pd.DataFrame(), pd.DataFrame({"rating": [1, 1, -1, 1, 1]})) == []


def test_each_threshold_raises_its_own_alert():
    import pandas as pd

    slow = metrics.alerts(_requests([9500] * 20), pd.DataFrame(), pd.DataFrame())
    assert [k for _, k in slow] == ["error"] and "8 s" in slow[0][0]
    failing = metrics.alerts(_requests([1000] * 50, failed=1), pd.DataFrame(), pd.DataFrame())
    assert [k for _, k in failing] == ["warning"]  # 2 %: to watch; 5 % and more: critical
    unhappy = metrics.alerts(_requests([1000] * 10), pd.DataFrame(), pd.DataFrame({"rating": [-1, -1, -1, 1, 1]}))
    assert len(unhappy) == 1 and "Avis négatifs" in unhappy[0][0]


def test_a_few_ratings_are_not_enough_for_an_alert():
    import pandas as pd

    assert metrics.alerts(_requests([1000] * 10), pd.DataFrame(), pd.DataFrame({"rating": [-1, -1]})) == []


def test_the_quality_page_says_the_harness_score_is_not_blind_and_holds_no_text_of_a_question():
    out = metrics.page("quality", "24 h", load=views)
    first = out["tiles"][0]
    assert first["value"] == "100 / 100" and "non aveugle" in first["status"]["text"]
    offline = json.loads(metrics.QUALITY_FILE.read_text(encoding="utf-8"))
    assert set(offline["harness"]) == {"commit", "date", "items", "score", "blind", "metrics"}
    assert all(isinstance(v, (int, float)) for v in offline["harness"]["metrics"].values())
    assert out["tags"]  # an alert, or "no alert"
    assert metrics.page("overview", "24 h", load=views)["tags"][0]["text"].endswith("voir la page Qualité")
