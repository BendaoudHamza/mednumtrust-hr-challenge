"""Question -> passages: dense (bge-m3) and full text, fused by rank (RRF), optionally reranked, filtered, expanded.

- Filters in SQL, before any ranking: the chunking strategy, the status (current documents unless the question asks for an
  old version) and the access of the passage for the user's role.
- CRAG-lite: when no passage reaches the threshold, one more search with the question expanded by the glossary (rules,
  no model); the better of the two sets is kept. Abstain only if both fail.
- Every decision is returned in `debug`: candidates with their scores, filters, the corrective search, what was kept.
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
from rag import glossary

DENSE_K = FULL_TEXT_K = 20  # candidates of each search
RRF_K = 60  # usual constant of reciprocal rank fusion
RERANK_K = 15  # candidates given to the cross-encoder
# Passages given to the model. Section chunks are short (about 150 tokens): 8 of them cost little to read, and with
# only 5 an answer in a lower-ranked chunk of another file was missed (DOC-008).
TOP_K = int(os.getenv("RAG_TOP_K", "8"))
# Below these, a passage is noise. Measured by rag/benchmark.py (docs/journal/core.md, step 4b): the best dense
# similarity of answerable questions is 0.497 to 0.78, of unanswerable ones 0.41 to 0.64. No threshold separates them,
# so the floor only drops noise and the model decides (found=false), then the code checks its answer.
MIN_RERANK = float(os.getenv("RAG_MIN_RERANK", "0.05"))
MIN_DENSE = float(os.getenv("RAG_MIN_DENSE", "0.40"))
# The cross-encoder costs 6.4 s per question on the API's CPU and changes only the order inside the first 5
# (recall@5 = 1.0 with and without it): off for documents. Still used by the NL2SQL.
RERANK = os.getenv("RAG_RERANK", "0") != "0"
CORRECTIVE = os.getenv("RAG_CORRECTIVE", "1") != "0"
# Which searches are fused: hybrid (the API), or one alone for the ablation of rag/benchmark.py.
SEARCH = os.getenv("RAG_SEARCH", "hybrid")
# Who reads what (db/persistent/081). Unknown role: the least.
ACCESS = {"employee": ["all"], "manager": ["all", "managers"], "hr_admin": ["all", "managers", "hr"]}
NEIGHBOUR_CHARS = 400

# The user asks about a former version: archived documents may answer.
OLD_VERSION = re.compile(
    r"\b(ancienne?s?|precedente?s?|anterieure?s?|archiv\w*|obsolete|perime\w*|avant (la|le) (nouvelle?|v\d)|"
    r"v ?\d\b|version \d|old(er)?|previous|former|earlier|outdated|superseded|used to)\b"
)
MONTHS = (
    "janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre|january|february|march|april|may|june|"
    "july|august|september|october|november|december"
)
COLUMNS = (
    "chunk_id, source_id, locator, title, section, text, status, version, doc_type, modified, superseded_by, page, "
    "is_table, prev_chunk_id, next_chunk_id, effective_from"
)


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
    effective_from: object
    scores: dict = field(default_factory=dict)
    context: str = ""  # text given to the model: the chunk with the end of the previous one and the start of the next
    not_in_force: list = field(default_factory=list)  # dates after the reference date found in the passage

    @property
    def score(self):
        """Cross-encoder relevance if it ran, else the dense similarity (0 when only the full text found it)."""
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


DEFAULT_STRATEGY = "section"  # measured best with the embeddings (rag/benchmark.py, step 4b)


def strategy():
    """The chunking strategy used for answers: RAG_STRATEGY, else "section" when loaded, else the only or first one."""
    wanted = os.getenv("RAG_STRATEGY")
    if wanted:
        return wanted
    with pool("app").connection() as con:
        names = [r[0] for r in con.execute("SELECT DISTINCT strategy FROM app.doc_chunks ORDER BY 1")]
    return DEFAULT_STRATEGY if DEFAULT_STRATEGY in names else (names[0] if names else None)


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


def _search(con, text, vector, name, archived, access):
    status = "" if archived else "AND status NOT IN ('archived', 'superseded', 'draft') AND superseded_by IS NULL"
    where = f"strategy = %s AND access = ANY(%s) {status}"
    dense = con.execute(
        f"SELECT chunk_id, 1 - (embedding <=> %s::vector) FROM app.doc_chunks WHERE {where} ORDER BY embedding <=> %s::vector LIMIT %s",
        (vector, name, access, vector, DENSE_K),
    ).fetchall()
    # Any word of the question may match (OR), the ranking does the rest.
    full_text = con.execute(
        "WITH q AS (SELECT nullif(replace(plainto_tsquery('french', unaccent(%s))::text, ' & ', ' | '), '')::tsquery AS q) "
        f"SELECT chunk_id, ts_rank_cd(fts, q.q) FROM app.doc_chunks, q WHERE q.q IS NOT NULL AND fts @@ q.q AND {where} "
        "ORDER BY 2 DESC LIMIT %s",
        (text, name, access, FULL_TEXT_K),
    ).fetchall()
    return dense, full_text


def _ranked(con, text, name, archived, access, rerank, timings, dense_text=None):
    """One search: dense + full text, RRF, then the cross-encoder if asked. -> passages, best first."""
    start = time.perf_counter()
    vector = "[" + ",".join(f"{v:.6f}" for v in ollama.embed([dense_text or text])[0]) + "]"
    timings["embed_ms"] = timings.get("embed_ms", 0) + round((time.perf_counter() - start) * 1000)
    start = time.perf_counter()
    dense, full_text = _search(con, text, vector, name, archived, access)
    fused = {}
    for ranking, kind in ((dense, "dense"), (full_text, "full_text")):
        if SEARCH != "hybrid" and kind != SEARCH:
            continue
        for rank, (chunk_id, score) in enumerate(ranking):
            entry = fused.setdefault(chunk_id, {"rrf": 0.0, "dense": 0.0})
            entry[kind] = round(float(score), 4)
            entry["rrf"] += 1 / (RRF_K + rank + 1)
    order = sorted(fused, key=lambda c: -fused[c]["rrf"])[:RERANK_K]
    rows = {r[0]: r for r in con.execute(f"SELECT {COLUMNS} FROM app.doc_chunks WHERE chunk_id = ANY(%s)", (order,)).fetchall()}
    passages = [Passage(*rows[c], scores=dict(fused[c])) for c in order if c in rows]
    timings["search_ms"] = timings.get("search_ms", 0) + round((time.perf_counter() - start) * 1000)
    if rerank:
        start = time.perf_counter()
        relevance = reranker.scores(text, [_rerank_text(p) for p in passages])
        timings["rerank_ms"] = timings.get("rerank_ms", 0) + round((time.perf_counter() - start) * 1000)
        if relevance:
            for p, s in zip(passages, relevance):
                p.scores["rerank"] = round(s, 4)
            passages.sort(key=lambda p: -p.scores["rerank"])
    return passages


def _threshold(passages):
    return MIN_RERANK if passages and "rerank" in passages[0].scores else MIN_DENSE


def _best(passages):
    """Relevance of the best passage, the signal for abstaining. Without the cross-encoder: the best dense similarity."""
    if not passages:
        return 0.0
    return max(p.scores["rerank"] for p in passages) if "rerank" in passages[0].scores else max(p.scores["dense"] for p in passages)


def retrieve(question, *, role="employee", archived=None, top_k=TOP_K, rerank=None, corrective=None, search_text=None, dense_text=None):
    """-> (passages, debug). archived: None or False = current documents only (rag.answer says when an old version is asked).

    search_text: the text searched, when it is not the question (the French version of an English question). The
    cross-encoder judges against the same text, so that both languages get the same passages.
    dense_text: another text for the dense search only (HyDE experiment in rag/benchmark.py; not used by the API).
    """
    started, timings = time.perf_counter(), {}
    text = search_text or question
    archived = False if archived is None else archived  # never cited: an old version is answered from the one in force
    rerank = RERANK if rerank is None else rerank
    corrective = CORRECTIVE if corrective is None else corrective
    access = ACCESS.get(role, ACCESS["employee"])
    debug = {
        "strategy": None,
        "archived_allowed": archived,
        "access": access,
        "searched": text,
        "candidates": [],
        "filtered": [],
        "selected": [],
        "timings": timings,
    }
    name = debug["strategy"] = strategy()
    if not name:
        return [], debug
    with pool("app").connection() as con:
        passages = _ranked(con, text, name, archived, access, rerank, timings, dense_text)
        threshold = debug["threshold"] = _threshold(passages)
        if corrective and _best(passages) < threshold:
            expanded = glossary.expand(text)
            step = debug["corrective"] = {"query": expanded, "best_before": round(_best(passages), 4)}
            if expanded != text:
                again = _ranked(con, expanded, name, archived, access, rerank, timings)
                step["best_after"] = round(_best(again), 4)
                if _best(again) > _best(passages):
                    passages, step["kept"] = again, "expanded"
                else:
                    step["kept"] = "first"
            else:
                step["kept"] = "first (nothing to expand)"
        debug["reranked"] = bool(passages) and "rerank" in passages[0].scores
        debug["candidates"] = [{"chunk_id": p.chunk_id, "source_id": p.source_id, **p.scores} for p in passages]
        kept = []
        for p in passages:
            if p.score < threshold:
                debug["filtered"].append({"chunk_id": p.chunk_id, "reason": f"score {p.score} < {threshold}"})
            elif len(kept) < top_k:
                kept.append(p)
        _expand(con, kept, access)
    for p in kept:
        p.not_in_force = future_dates(p.text)
        if p.effective_from and p.effective_from > REFERENCE_DATE:
            p.not_in_force.insert(0, p.effective_from.isoformat())
    debug["selected"] = [
        {"chunk_id": p.chunk_id, "source_id": p.source_id, "score": p.score, "current": p.current, "not_in_force": p.not_in_force}
        for p in kept
    ]
    timings["total_ms"] = round((time.perf_counter() - started) * 1000)
    return kept, debug


def _rerank_text(p):
    return " - ".join(x for x in (p.title, p.section) if x) + "\n" + p.text


def _expand(con, passages, access):
    """Neighbours give the start of a list or the end of a sentence cut by the chunking. Tables are kept whole, alone."""
    ids = [n for p in passages if not p.is_table for n in (p.prev_chunk_id, p.next_chunk_id) if n]
    near = (
        dict(
            con.execute("SELECT chunk_id, text FROM app.doc_chunks WHERE chunk_id = ANY(%s) AND access = ANY(%s)", (ids, access)).fetchall()
        )
        if ids
        else {}
    )
    chosen = {p.chunk_id for p in passages}
    for p in passages:
        before = near.get(p.prev_chunk_id, "") if not p.is_table and p.prev_chunk_id not in chosen else ""
        after = near.get(p.next_chunk_id, "") if not p.is_table and p.next_chunk_id not in chosen else ""
        p.context = "\n".join(
            x
            for x in (f"[…] {before[-NEIGHBOUR_CHARS:]}" if before else "", p.text, f"{after[:NEIGHBOUR_CHARS]} […]" if after else "")
            if x
        )
        if p.is_table:
            tables = con.execute(
                "SELECT data FROM app.doc_tables WHERE source_id = %s AND (locator = %s OR page = %s) AND access = ANY(%s)",
                (p.source_id, p.locator, p.page, access),
            ).fetchall()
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
