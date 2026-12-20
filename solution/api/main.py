import logging
import threading
import time
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import learning
from fastapi import FastAPI, HTTPException

from api import no_echo, pipeline, safety, sensitive, store
from api.contract import ChatRequest, ChatResponse, FeedbackRequest, FeedbackResponse
from core import database
from core.config import OLLAMA_URL, REFERENCE_DATE
from nl2sql import reranker, retrieval
from rag.retrieve import ready as documents_ready

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_):
    safety.log_active()
    # Each query login reaches its own chatbot role only (the staff login can never become chatbot_hr): else no start.
    problems = database.check_logins()
    if problems:
        raise RuntimeError("database logins: " + "; ".join(problems))
    sensitive.values()  # loaded now rather than at the first answer
    # In the background: the API answers without reranking until the model is in memory.
    threading.Thread(target=reranker.load, daemon=True).start()
    yield


app = FastAPI(title="MNT-RH Assistant", lifespan=lifespan)
REFUSED_QUESTION = "[message refusé]"


@app.post("/chat")
def chat(req: ChatRequest) -> ChatResponse:
    start = time.perf_counter()
    message_id = uuid4()
    try:
        res = pipeline.answer(req)
    except Exception as exc:
        # The contract holds even when we fail; the details stay in the logs.
        log.exception("pipeline failed for %s", message_id)
        res = pipeline.Result(
            answer="Un problème technique m'empêche de répondre. Merci de réessayer.",
            rewritten_question=req.message,
            route="failure",
            failure=f"{type(exc).__name__}: {exc}",
        )
    latency_ms = round((time.perf_counter() - start) * 1000)
    try:
        store.log_interaction(req, res, message_id, latency_ms)
    except Exception:
        log.exception("could not log interaction %s", message_id)
    # A refused message is not given back, not even cleaned: the rewritten question then only says it was refused.
    rewritten = REFUSED_QUESTION if res.refused or res.route == "failure" else res.rewritten_question
    # The boundary: no field may carry markup or script from the message, whatever the route (api/no_echo.py).
    return no_echo.response(
        ChatResponse(
            answer=res.answer,
            refused=res.refused,
            needs_clarification=res.needs_clarification,
            sql=res.sql,
            sql_result=res.sql_result,
            sources=res.sources,
            retrieved=res.retrieved,
            rewritten_question=rewritten,
            message_id=message_id,
        )
    )


@app.post("/feedback")
def feedback(req: FeedbackRequest) -> FeedbackResponse:
    try:
        learning.handle_feedback(req.model_dump(), req.user.model_dump())
    except Exception:
        log.exception("could not store feedback")
        raise HTTPException(503, "feedback not stored") from None
    return FeedbackResponse(ok=True)


@app.get("/health")
def health():
    try:
        store.ping()
    except Exception:
        raise HTTPException(503, "database unavailable") from None
    try:
        loaded = [m["name"] for m in httpx.get(f"{OLLAMA_URL}/api/ps", timeout=2).json()["models"]]
    except Exception:
        loaded = None  # reported, but not fatal: models may still be downloading
    # Both one-shot jobs must have finished: the NL2SQL knowledge base (kb) and the document index (docs).
    try:
        kb = bool(retrieval.knowledge()) and documents_ready()
    except Exception:
        kb = False  # a job has not finished yet
    return {
        "status": "ok",
        "reference_date": REFERENCE_DATE.isoformat(),
        "models_loaded": loaded,
        "guardrails": safety.ACTIVE,
        "sensitive_values": sensitive.ready(),
        "knowledge_base": kb,
        "reranker": reranker.ready(),
    }
