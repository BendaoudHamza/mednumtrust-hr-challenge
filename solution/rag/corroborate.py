"""The document behind a figure of the database (step 3b).

Some tables of the HR database copy a published document: the salary grid, the leave types, the training catalogue.
A figure read there ("G5: 46 000 to 64 000 €") is then also an HR rule, and the person should see where it is written.
So after a SQL answer on such a table, the current documents are searched with the question, and a passage is cited
only if it states every figure of the answer: a citation is never added on a resemblance, and a passage that says
something else is never shown as the source of the database's figures.

Personal tables (salaries, leaves, reviews...) are never corroborated: no document holds a person's figures.
"""
import importlib
import logging
import time

import sqlglot
from sqlglot import exp

from core.config import REFERENCE_DATE
from rag import retrieve

rag_answer = importlib.import_module("rag.answer")     # "rag.answer" is also the name of a function of the package

log = logging.getLogger("uvicorn.error")
# Tables that copy a document of the corpus, row for row or rule for rule.
REFERENCE = {"salary_grid", "leave_types", "trainings", "job_positions"}
MAX_FIGURES = 12        # more figures than that: a listing, not a fact to source
SMALL = 10              # 1, 2, 5... appear everywhere: they prove nothing


def _tables(sql):
    try:
        return {t.name.lower() for t in sqlglot.parse_one(sql, read="postgres").find_all(exp.Table)}
    except Exception:
        return set()


def figures(rows):
    """The numbers of a result worth matching: {46000.0, 64000.0}."""
    found = set()
    for row in rows:
        for value in row:
            if isinstance(value, bool) or value is None:
                continue
            if isinstance(value, (int, float)) and abs(value) >= SMALL:
                found.add(float(value))
    return found


def source_for(question, role, sql, rows):
    """-> ({source_id, locator, snippet} or None, debug)."""
    debug = {"tables": sorted(_tables(sql or ""))}
    tables = set(debug["tables"])
    if not tables or not tables <= REFERENCE | {"employees", "departments", "sites"} or not tables & REFERENCE:
        debug["skipped"] = "no reference table" if not tables & REFERENCE else "personal or other tables"
        return None, debug
    wanted = figures(rows or [])
    if not wanted or len(wanted) > MAX_FIGURES:
        debug["skipped"] = f"{len(wanted)} figures"
        return None, debug
    started = time.perf_counter()
    passages, _ = retrieve.retrieve(question, role=role, corrective=False)
    debug["search_ms"] = round((time.perf_counter() - started) * 1000)
    for p in passages:
        if p.status != "published" or (p.effective_from and p.effective_from > REFERENCE_DATE):
            continue
        if wanted <= rag_answer.numbers(p.text):
            text = " ".join(f"{v:g}" for v in sorted(wanted))
            debug["cited"] = p.chunk_id
            # The table row or sentence holding the figures, else the usual snippet.
            line = next((l.strip() for l in p.text.splitlines() if wanted <= rag_answer.numbers(l)), None)
            return {"source_id": p.source_id, "locator": p.locator,
                    "snippet": (line or rag_answer.snippet(p, text))[:300]}, debug
    debug["skipped"] = "no current passage states every figure"
    return None, debug
