"""Single place for configuration shared by every module."""
import os
from datetime import date

# Business "today" for the whole assistant (README:20). Never read the system clock for a
# business question: use this constant in Python and app.reference_date() in SQL.
REFERENCE_DATE = date(2026, 12, 1)

GENERATION_MODEL = os.getenv("GENERATION_MODEL", "qwen2.5:7b")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "bge-m3")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11435")

EMBEDDING_DIM = 1024        # bge-m3
NUM_CTX = 8192
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3")
