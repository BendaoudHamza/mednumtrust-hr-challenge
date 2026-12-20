"""Console server: the React app, its monitoring JSON and a server-side proxy to the assistant API.

- /metrics/{page}?period=...: the figures of the Streamlit dashboard (console/server/metrics.py), read through
  dashboard.data, i.e. the login mnt_dashboard on the views of schema "monitoring" only.
- /chat and /feedback: forwarded to the API service (API_URL) from the server, so that the browser talks only to the
  console and the API opens no CORS. The browser names a demo persona; the server maps it to the simulated SSO user,
  so no other employee id can be sent from the page.
- Everything else: the built React app (web/dist).

Nothing here connects to an HR table, and no exception text is ever returned (it may hold a host or a login name).
"""

import logging
import os
import re
from datetime import datetime
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from console.server import metrics

log = logging.getLogger("console")

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
DIST = Path(os.getenv("CONSOLE_DIST", Path(__file__).resolve().parent.parent / "web" / "dist"))
TIMEOUT = httpx.Timeout(90, connect=5)
MAX_MESSAGE = 2000

# Simulated SSO (demo): the only identities the console can send.
PERSONAS = {
    "employee": {"label": "Employee 43", "user": {"employee_id": 43, "role": "employee"}},
    "manager": {"label": "Manager 29", "user": {"employee_id": 29, "role": "manager"}},
    "hr_admin": {"label": "HR admin 11", "user": {"employee_id": 11, "role": "hr_admin"}},
}
SESSION = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

# What the console shows of a /chat answer: the contract fields, nothing more.
CHAT_FIELDS = ("answer", "refused", "needs_clarification", "sql", "sql_result", "sources", "rewritten_question", "message_id")

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)

app = FastAPI(title="MNT-RH console", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith(("/metrics", "/chat", "/feedback", "/personas", "/health")):
        response.headers["Cache-Control"] = "no-store"
    return response


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    persona: str
    session_id: str
    message: str = Field(min_length=1, max_length=MAX_MESSAGE)


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    persona: str
    session_id: str
    message_id: str | None = Field(default=None, max_length=64)
    rating: int | None = Field(default=None, ge=-1, le=1)
    correction: str | None = Field(default=None, max_length=MAX_MESSAGE)


def _user(persona, session_id):
    if persona not in PERSONAS:
        raise HTTPException(422, "unknown persona")
    if not SESSION.match(session_id):
        raise HTTPException(422, "invalid session id")
    return dict(PERSONAS[persona]["user"])


def route_of(body):
    """The route, derived from the response (the API does not return it): what the console shows in its panel."""
    if body.get("refused"):
        return "refused"
    if body.get("needs_clarification"):
        return "clarification"
    has_sql, has_sources = body.get("sql_result") is not None or bool(body.get("sql")), bool(body.get("sources"))
    if has_sql and has_sources:
        return "hybrid (database + documents)"
    if has_sql:
        return "database (SQL)"
    if has_sources:
        return "documents"
    return "other (policy, preference or no source)"


async def _forward(path, payload):
    try:
        async with httpx.AsyncClient(base_url=API_URL, timeout=TIMEOUT) as client:
            response = await client.post(path, json=payload)
    except httpx.HTTPError as exc:
        log.warning("api call %s failed: %s", path, type(exc).__name__)
        raise HTTPException(502, "the assistant API cannot be reached") from None
    if response.status_code >= 400:
        raise HTTPException(
            502 if response.status_code >= 500 else response.status_code, f"the assistant API answered {response.status_code}"
        )
    return response.json()


@app.get("/personas")
def personas():
    return [
        {"id": key, "label": p["label"], "role": p["user"]["role"], "employee_id": p["user"]["employee_id"]} for key, p in PERSONAS.items()
    ]


@app.post("/chat")
async def chat(body: ChatIn):
    user = _user(body.persona, body.session_id)
    answer = await _forward("/chat", {"session_id": body.session_id, "user": user, "message": body.message})
    out = {key: answer.get(key) for key in CHAT_FIELDS}
    out["sources"] = [{k: s.get(k) for k in ("source_id", "locator", "snippet")} for s in out.get("sources") or []]
    out["route"] = route_of(out)
    return out


@app.post("/feedback")
async def feedback(body: FeedbackIn):
    user = _user(body.persona, body.session_id)
    payload = {
        "session_id": body.session_id,
        "user": user,
        "message_id": body.message_id,
        "rating": body.rating,
        "correction": body.correction,
    }
    answer = await _forward("/feedback", payload)
    return {"ok": bool(answer.get("ok"))}


@app.get("/metrics/{name}")
def page(name: str, period: str = Query("24 h"), since: str | None = Query(None, max_length=40)):
    if name not in metrics.PAGES:
        raise HTTPException(404, "unknown page")
    if period not in metrics.PERIODS:
        raise HTTPException(422, "unknown period")
    if since is not None:
        try:
            since = datetime.fromisoformat(since.replace("Z", "+00:00")).isoformat()
        except ValueError:
            raise HTTPException(422, "since must be an ISO date and time") from None
    try:
        return metrics.page(name, period, since=since)
    except Exception as exc:  # never the exception text: it may hold a host or a login name
        log.warning("metrics %s failed: %s", name, type(exc).__name__)
        return JSONResponse(
            {"empty": True, "error": f"Cannot read the monitoring views ({type(exc).__name__}). Is the database up?"}, status_code=503
        )


@app.get("/metrics")
def pages():
    return {"pages": list(metrics.PAGES), "periods": list(metrics.PERIODS)}


@app.get("/health")
def health():
    return {"status": "ok"}


if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    """The React app: a file of dist when it exists, else index.html (the pages use #/ routes)."""
    if path:
        candidate = (DIST / path).resolve()
        if candidate.is_file() and DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
    index = DIST / "index.html"
    if not index.is_file():
        raise HTTPException(404, "the web app is not built (console/web: npm run build)")
    return FileResponse(index)
