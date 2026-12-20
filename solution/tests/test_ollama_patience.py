"""The index-building jobs wait for Ollama and retry transient failures (fake Ollama, fake clock: no real wait)."""

import httpx
import pytest

from core import ollama


class Clock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def sleep(self, s):
        self.slept.append(s)
        self.now += s

    def __call__(self):
        return self.now


def fake(monkeypatch, handler):
    monkeypatch.setattr(ollama, "_client", httpx.Client(base_url="http://ollama.test", transport=httpx.MockTransport(handler)))


def tags_ok():
    return httpx.Response(200, json={"models": [{"name": f"{ollama.EMBEDDING_MODEL}:latest"}]})


def test_embeddings_survive_timeouts_and_a_server_error(monkeypatch):
    calls = {"embed": 0}

    def handler(request):
        if request.url.path == "/api/tags":
            return tags_ok()
        calls["embed"] += 1
        if calls["embed"] == 1:
            raise httpx.ReadTimeout("model still loading", request=request)
        if calls["embed"] == 2:
            return httpx.Response(500, json={"error": "busy"})
        n = len(__import__("json").loads(request.content)["input"])
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]] * n})

    fake(monkeypatch, handler)
    clock = Clock()
    out = ollama.embed_patiently([f"text {i}" for i in range(70)], batch=32, sleep=clock.sleep, clock=clock)
    assert len(out) == 70
    assert calls["embed"] == 5  # 2 failures, then 3 batches (32 + 32 + 6)
    assert clock.slept == [2.0, 4.0]


def test_it_waits_until_the_model_is_pulled(monkeypatch):
    seen = {"tags": 0}

    def handler(request):
        if request.url.path == "/api/tags":
            seen["tags"] += 1
            if seen["tags"] < 4:
                return httpx.Response(200, json={"models": []})  # Ollama up, model not pulled yet
            return tags_ok()
        return httpx.Response(200, json={"embeddings": [[1.0]]})

    fake(monkeypatch, handler)
    clock = Clock()
    assert ollama.embed_patiently(["a"], sleep=clock.sleep, clock=clock) == [[1.0]]
    assert seen["tags"] == 4 and clock.slept == [2.0, 4.0, 8.0]


def test_the_backoff_is_capped_and_the_budget_ends_it(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    fake(monkeypatch, handler)
    clock = Clock()
    with pytest.raises(httpx.ConnectError):
        ollama.embed_patiently(["a"], budget=600, sleep=clock.sleep, clock=clock)
    assert max(clock.slept) == 30.0
    assert sum(clock.slept) <= 600


def test_a_wrong_request_is_not_retried(monkeypatch):
    calls = {"embed": 0}

    def handler(request):
        if request.url.path == "/api/tags":
            return tags_ok()
        calls["embed"] += 1
        return httpx.Response(400, json={"error": "bad input"})

    fake(monkeypatch, handler)
    clock = Clock()
    with pytest.raises(httpx.HTTPStatusError):
        ollama.embed_patiently(["a"], sleep=clock.sleep, clock=clock)
    assert calls["embed"] == 1 and clock.slept == []


def test_both_jobs_use_the_patient_embedding():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    assert "ollama.embed_patiently(" in (root / "nl2sql" / "build_kb.py").read_text(encoding="utf-8")
    assert "embed=ollama.embed_patiently" in (root / "rag" / "load.py").read_text(encoding="utf-8")
