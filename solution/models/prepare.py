"""Download the models into their volumes if missing (Ollama models, reranker), then load them so the first question is fast."""
import json
import sys
import time

import httpx

from core.config import EMBEDDING_MODEL, GENERATION_MODEL, OLLAMA_URL, RERANKER_MODEL

MAX_FAILURES = 30
CHECK_EVERY = 20          # seconds
MIN_SPEED = 300_000       # bytes per second


def installed(client):
    names = [m["name"] for m in client.get("/api/tags").raise_for_status().json()["models"]]
    return set(names) | {n.removesuffix(":latest") for n in names}


def pull(client, model):
    """Download a model. Ollama resumes partial downloads, so reconnecting is cheap.

    Near the end, the last chunks can crawl on a throttled connection for a very long time:
    under MIN_SPEED for CHECK_EVERY seconds, we drop the connection and start a new one.
    """
    failures = 0
    while failures < MAX_FAILURES:
        try:
            checked, before = time.monotonic(), None
            with client.stream("POST", "/api/pull", json={"model": model}) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    event = json.loads(line)
                    if "error" in event:
                        raise RuntimeError(event["error"])
                    elapsed = time.monotonic() - checked
                    if not event.get("total") or elapsed < CHECK_EVERY:
                        continue
                    now = event.get("completed", 0)
                    print(f"{model}: {100 * now / event['total']:.0f}% of {event['total'] / 1e9:.1f} GB", flush=True)
                    if before is not None and 0 <= now - before < MIN_SPEED * elapsed:
                        raise RuntimeError("download too slow, reconnecting")
                    checked, before = time.monotonic(), now
            return
        except (httpx.HTTPError, RuntimeError) as exc:
            failures += 1
            print(f"{model}: {exc} (retry {failures}/{MAX_FAILURES})", flush=True)
            time.sleep(3)
    sys.exit(f"could not pull {model}: run 'docker compose up' again to resume")


def fetch_reranker():
    """Not fatal: without it, the examples are ranked by embeddings alone."""
    from huggingface_hub import snapshot_download
    files = {"allow_patterns": ["*.json", "*.safetensors", "*.model"], "ignore_patterns": ["onnx/*"]}
    try:
        snapshot_download(RERANKER_MODEL, local_files_only=True, **files)
        return print(f"{RERANKER_MODEL}: already there")
    except Exception:
        pass
    for attempt in range(1, 6):
        try:
            snapshot_download(RERANKER_MODEL, **files)
            return print(f"{RERANKER_MODEL}: downloaded")
        except Exception as exc:
            print(f"{RERANKER_MODEL}: {type(exc).__name__} (retry {attempt}/5)", flush=True)
            time.sleep(3)


def main():
    fetch_reranker()
    with httpx.Client(base_url=OLLAMA_URL, timeout=httpx.Timeout(600, connect=10)) as client:
        for model in (GENERATION_MODEL, EMBEDDING_MODEL):
            if model not in installed(client):
                pull(client, model)
        # A real inference, not only a load: the first one after a start is far slower than the next.
        client.post("/api/generate", json={"model": GENERATION_MODEL, "prompt": "Bonjour", "stream": False,
                                           "options": {"num_predict": 5}}).raise_for_status()
        client.post("/api/embed", json={"model": EMBEDDING_MODEL, "input": "ok"}).raise_for_status()
        for m in client.get("/api/ps").json()["models"]:
            print(f"loaded {m['name']}: {m['size_vram'] / 1e9:.2f} GB in VRAM of {m['size'] / 1e9:.2f} GB")


if __name__ == "__main__":
    main()
