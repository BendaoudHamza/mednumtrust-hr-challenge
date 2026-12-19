"""Cross-encoder on CPU. Weights come from a local folder or volume, never from the network at request time."""
import logging
import os
import threading
import time

from core.config import RERANKER_MODEL

log = logging.getLogger("uvicorn.error")
_model = None
_lock = threading.Lock()


def load():
    global _model
    os.environ["HF_HUB_OFFLINE"] = "1"
    try:
        from sentence_transformers import CrossEncoder
        start = time.perf_counter()
        model = CrossEncoder(RERANKER_MODEL, device="cpu", max_length=256)
        model.predict([("warm", "up")])
        _model = model
        log.info("reranker %s loaded in %.1f s", RERANKER_MODEL, time.perf_counter() - start)
    except Exception as exc:        # weights not downloaded yet: retrieval falls back on the embeddings
        log.warning("reranker unavailable (%s: %s)", type(exc).__name__, str(exc)[:200])


def ready():
    return _model is not None


def scores(query, texts):
    """Relevance between 0 and 1 for each text, or None when the model is not available."""
    if _model is None or not texts:
        return None
    with _lock:
        return [float(s) for s in _model.predict([(query, t) for t in texts], show_progress_bar=False)]
