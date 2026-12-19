"""Minimal Ollama client shared by every module."""
import httpx

from core.config import EMBEDDING_MODEL, GENERATION_MODEL, NUM_CTX, OLLAMA_URL

_client = httpx.Client(base_url=OLLAMA_URL, timeout=httpx.Timeout(45, connect=3))


def chat(system, user, *, max_tokens=500, temperature=0, seed=0, schema=None, model=None, timeout=45):
    """Returns (text, {"prompt_tokens", "completion_tokens"}). `schema` forces a JSON answer."""
    body = {"model": model or GENERATION_MODEL, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": temperature, "seed": seed, "num_ctx": NUM_CTX, "num_predict": max_tokens}}
    if schema:
        body["format"] = schema
    data = _client.post("/api/chat", json=body, timeout=timeout).raise_for_status().json()
    return data["message"]["content"], {"prompt_tokens": data.get("prompt_eval_count", 0),
                                        "completion_tokens": data.get("eval_count", 0)}


def embed(texts):
    """One normalised vector per text."""
    data = _client.post("/api/embed", json={"model": EMBEDDING_MODEL, "input": list(texts)}).raise_for_status().json()
    return data["embeddings"]
