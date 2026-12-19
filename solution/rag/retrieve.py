"""Question -> passages: dense (bge-m3) and full text, fused by rank (RRF), reranked, filtered by status, expanded.

Every decision is returned in `debug`: candidates with their scores, what the status filter removed, what was kept.
"""
import os
import re
import time
from dataclasses import dataclass, field

from core import ollama
from core.config import REFERENCE_DATE
from core.database import pool
from nl2sql import reranker
from nl2sql.text import fold

DENSE_K = FULL_TEXT_K = 20      # candidates of each search
RRF_K = 60                      # usual constant of reciprocal rank fusion
RERANK_K = 15                   # candidates given to the cross-encoder
TOP_K = 5                       # passages given to the model
# Below these, the documents do not hold the answer: say so instead of answering. To calibrate on the real index.
MIN_RERANK = float(os.getenv("RAG_MIN_RERANK", "0.05"))
MIN_DENSE = float(os.getenv("RAG_MIN_DENSE", "0.45"))
RERANK = os.getenv("RAG_RERANK", "1") != "0"
NEIGHBOUR_CHARS = 400

# The user asks about a former version: archived documents may answer.
OLD_VERSION = re.compile(r"\b(ancienne?s?|precedente?s?|anterieure?s?|archiv\w*|obsolete|perime\w*|avant (la|le) (nouvelle?|v\d)|"
                         r"v ?\d\b|version \d|old(er)?|previous|former|earlier|outdated|superseded|used to)\b")
MONTHS = "janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre|january|february|march|april|may|june|" \
         "july|august|september|october|november|december"
COLUMNS = ("chunk_id, source_id, locator, title, section, text, status, version, doc_type, modified, superseded_by, page, "
           "is_table, prev_chunk_id, next_chunk_id")


@dataclass
class Passage:
    chunk_id: str
    source_id: str
    locator: str
    title: str
    section: str
    text: str
    status: str
    version: str
    doc_type: str
    modified: object
    superseded_by: str
    page: int
    is_table: bool
    prev_chunk_id: str
    next_chunk_id: str
    scores: dict = field(default_factory=dict)
    context: str = ""           # text given to the model: the chunk with the end of the previous one and the start of the next
    not_in_force: list = field(default_factory=list)       # dates after the reference date found in the passage

    @property
    def score(self):
        return self.scores.get("rerank", self.scores.get("dense", 0.0))

    @property
    def current(self):
        return self.status not in ("archived", "superseded", "draft") and not self.superseded_by

    @property
    def authority(self):
        """Order of trust when two current passages disagree: policy or agreement, then intranet page, then news."""
        path = self.source_id.lower()
        if "actualit" in path or "news" in path:
            return 0
        return 2 if path.endswith(".pdf") or (self.doc_type or "").lower() in ("policy", "agreement", "politique", "accord") else 1


def strategy():
    """The chunking strategy used for answers: RAG_STRATEGY, else the only one loaded, else the first by name."""
    wanted = os.getenv("RAG_STRATEGY")
    if wanted:
        return wanted
    with pool("app").connection() as con:
        names = [r[0] for r in con.execute("SELECT DISTINCT strategy FROM app.doc_chunks ORDER BY 1")]
    return names[0] if names else None


def ready():
    with pool("app").connection() as con:
        return bool(con.execute("SELECT EXISTS (SELECT 1 FROM app.doc_chunks)").fetchone()[0])


def future_dates(text):
    """Dates later than the reference date written in a passage: "1er avril 2027", "mars 2027", "15/01/2027", "2027"."""
    found = []
    numeric = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.]((?:19|20)\d\d)\b")
    for m in numeric.finditer(text):
        day, month, year = map(int, m.groups())
        if (year, month, day) > (REFERENCE_DATE.year, REFERENCE_DATE.month, REFERENCE_DATE.day):
            found.append(m[0])
    for m in re.finditer(rf"\b(?:(\d{{1,2}})(?:er)? )?((?:{MONTHS}) )?((?:19|20)\d\d)\b", fold(numeric.sub(" ", text))):
        if int(m[3]) > REFERENCE_DATE.year:
            found.append(m[0].strip())
    return list(dict.fromkeys(found))


def _search(con, question, vector, name, archived):
    status = "" if archived else "AND status NOT IN ('archived', 'superseded', 'draft') AND superseded_by IS NULL"
    dense = con.execute(
        f"SELECT chunk_id, 1 - (embedding <=> %s::vector) FROM app.doc_chunks WHERE strategy = %s {status} "
        "ORDER BY embedding <=> %s::vector LIMIT %s", (vector, name, vector, DENSE_K)).fetchall()
    # Any word of the question may match (OR), the ranking does the rest.
    full_text = con.execute(
        "WITH q AS (SELECT nullif(replace(plainto_tsquery('french', unaccent(%s))::text, ' & ', ' | '), '')::tsquery AS q) "
        f"SELECT chunk_id, ts_rank_cd(fts, q.q) FROM app.doc_chunks, q WHERE q.q IS NOT NULL AND fts @@ q.q AND strategy = %s {status} "
        "ORDER BY 2 DESC LIMIT %s", (question, name, FULL_TEXT_K)).fetchall()
    return dense, full_text


def retrieve(question, *, archived=None, top_k=TOP_K):
    """-> (passages, debug). archived: None = only when the question asks about an old version."""
    started, timings = time.perf_counter(), {}
    archived = bool(OLD_VERSION.search(fold(question))) if archived is None else archived
    debug = {"strategy": None, "archived_allowed": archived, "candidates": [], "filtered": [], "selected": [], "timings": timings}
    name = debug["strategy"] = strategy()
    if not name:
        return [], debug
    vector = "[" + ",".join(f"{v:.6f}" for v in ollama.embed([question])[0]) + "]"
    timings["embed_ms"] = round((time.perf_counter() - started) * 1000)
    with pool("app").connection() as con:
        dense, full_text = _search(con, question, vector, name, archived)
        fused = {}
        for ranking, kind in ((dense, "dense"), (full_text, "full_text")):
            for rank, (chunk_id, score) in enumerate(ranking):
                entry = fused.setdefault(chunk_id, {"rrf": 0.0})
                entry[kind] = round(float(score), 4)
                entry["rrf"] += 1 / (RRF_K + rank + 1)
        order = sorted(fused, key=lambda c: -fused[c]["rrf"])[:RERANK_K]
        rows = {r[0]: r for r in con.execute(f"SELECT {COLUMNS} FROM app.doc_chunks WHERE chunk_id = ANY(%s)", (order,)).fetchall()}
        passages = [Passage(*rows[c], scores=fused[c]) for c in order if c in rows]
        timings["search_ms"] = round((time.perf_counter() - started) * 1000) - timings["embed_ms"]

        start = time.perf_counter()
        relevance = reranker.scores(question, [_rerank_text(p) for p in passages]) if RERANK else None
        if relevance:
            for p, s in zip(passages, relevance):
                p.scores["rerank"] = round(s, 4)
            passages.sort(key=lambda p: -p.scores["rerank"])
        timings["rerank_ms"] = round((time.perf_counter() - start) * 1000)
        debug["reranked"] = relevance is not None
        debug["candidates"] = [{"chunk_id": p.chunk_id, "source_id": p.source_id, **p.scores} for p in passages]

        threshold = MIN_RERANK if relevance is not None else MIN_DENSE
        debug["threshold"] = threshold
        kept = []
        for p in passages:
            if p.score < threshold:
                debug["filtered"].append({"chunk_id": p.chunk_id, "reason": f"score {p.score} < {threshold}"})
            elif len(kept) < top_k:
                kept.append(p)
        _expand(con, kept)
    for p in kept:
        p.not_in_force = future_dates(p.text)
    debug["selected"] = [{"chunk_id": p.chunk_id, "source_id": p.source_id, "score": p.score, "current": p.current,
                          "not_in_force": p.not_in_force} for p in kept]
    timings["total_ms"] = round((time.perf_counter() - started) * 1000)
    return kept, debug


def _rerank_text(p):
    return " - ".join(x for x in (p.title, p.section) if x) + "\n" + p.text


def _expand(con, passages):
    """Neighbours give the start of a list or the end of a sentence cut by the chunking. Tables are kept whole, alone."""
    ids = [n for p in passages if not p.is_table for n in (p.prev_chunk_id, p.next_chunk_id) if n]
    near = dict(con.execute("SELECT chunk_id, text FROM app.doc_chunks WHERE chunk_id = ANY(%s)", (ids,)).fetchall()) if ids else {}
    chosen = {p.chunk_id for p in passages}
    for p in passages:
        before = near.get(p.prev_chunk_id, "") if not p.is_table and p.prev_chunk_id not in chosen else ""
        after = near.get(p.next_chunk_id, "") if not p.is_table and p.next_chunk_id not in chosen else ""
        p.context = "\n".join(x for x in (f"[…] {before[-NEIGHBOUR_CHARS:]}" if before else "", p.text,
                                           f"{after[:NEIGHBOUR_CHARS]} […]" if after else "") if x)
        if p.is_table:
            tables = con.execute("SELECT data FROM app.doc_tables WHERE source_id = %s AND (locator = %s OR page = %s)",
                                 (p.source_id, p.locator, p.page)).fetchall()
            p.context += "".join("\n" + render_table(t[0]) for t in tables)


def render_table(data):
    """A structured table as text lines: "column: value; column: value"."""
    columns, rows = data.get("columns") or [], data.get("rows") or []
    if not rows:
        return str(data.get("text") or "")
    lines = [f"Tableau structuré{(' : ' + data['title']) if data.get('title') else ''}"]
    for row in rows[:60]:
        if isinstance(row, dict):
            lines.append("; ".join(f"{k}: {v}" for k, v in row.items()))
        else:
            lines.append("; ".join(f"{c}: {v}" for c, v in zip(columns, row)) if columns else "; ".join(map(str, row)))
    return "\n".join(lines)
