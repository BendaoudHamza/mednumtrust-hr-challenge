"""Minimal Ollama client shared by every module."""

import logging
import time

import httpx

from core.config import EMBEDDING_MODEL, GENERATION_MODEL, NUM_CTX, OLLAMA_URL

_client = httpx.Client(base_url=OLLAMA_URL, timeout=httpx.Timeout(45, connect=3))


def chat(system, user, *, max_tokens=500, temperature=0, seed=0, schema=None, model=None, timeout=45):
    """Returns (text, {"prompt_tokens", "completion_tokens"}). `schema` forces a JSON answer."""
    body = {
        "model": model or GENERATION_MODEL,
        "stream": False,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "options": {"temperature": temperature, "seed": seed, "num_ctx": NUM_CTX, "num_predict": max_tokens},
    }
    if schema:
        body["format"] = schema
    data = _client.post("/api/chat", json=body, timeout=timeout).raise_for_status().json()
    return data["message"]["content"], {"prompt_tokens": data.get("prompt_eval_count", 0), "completion_tokens": data.get("eval_count", 0)}


def embed(texts):
    """One normalised vector per text."""
    data = _client.post("/api/embed", json={"model": EMBEDDING_MODEL, "input": list(texts)}).raise_for_status().json()
    return data["embeddings"]


# The one-shot jobs that build the indexes (kb, docs) run while Ollama may still be loading a model, or while another
# process holds the GPU: a slow or refused call is then expected, not a fault. They wait and retry, with a bounded
# budget, so a fresh machine never needs a second `docker compose up`. A wrong request (4xx) is not retried.
PATIENCE_S = 600
BATCH = 32
_log = logging.getLogger(__name__)


def _transient(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return isinstance(exc, (httpx.TimeoutException, httpx.TransportError))


def patiently(call, *, budget=PATIENCE_S, what="Ollama call", sleep=time.sleep, clock=time.monotonic):
    """Runs `call()` until it succeeds; on a transient error waits 2, 4, 8... s (30 s at most) until `budget` s are spent."""
    deadline, delay = clock() + budget, 2.0
    while True:
        try:
            return call()
        except Exception as exc:
            if not _transient(exc) or clock() + delay > deadline:
                raise
            _log.warning("%s failed (%s), retrying in %.0f s", what, type(exc).__name__, delay)
            sleep(delay)
            delay = min(delay * 2, 30.0)


def wait_ready(model=None, *, budget=PATIENCE_S, sleep=time.sleep, clock=time.monotonic):
    """Waits until Ollama answers and lists `model` (the embedding model by default)."""
    wanted = model or EMBEDDING_MODEL

    def listed():
        names = [m["name"] for m in _client.get("/api/tags", timeout=5).raise_for_status().json().get("models", [])]
        if not any(n == wanted or n.split(":")[0] == wanted.split(":")[0] for n in names):
            raise httpx.TransportError(f"{wanted} not pulled yet")
        return True

    return patiently(listed, budget=budget, what="Ollama readiness", sleep=sleep, clock=clock)


def embed_patiently(texts, *, budget=PATIENCE_S, batch=BATCH, sleep=time.sleep, clock=time.monotonic):
    """embed() for the index-building jobs: waits for Ollama, then embeds by batches, each retried on a transient error."""
    texts = list(texts)
    wait_ready(budget=budget, sleep=sleep, clock=clock)
    out = []
    for start in range(0, len(texts), batch):
        part = texts[start : start + batch]
        out += patiently(
            lambda part=part: embed(part), budget=budget, what=f"embedding {start + len(part)}/{len(texts)}", sleep=sleep, clock=clock
        )
    return out
