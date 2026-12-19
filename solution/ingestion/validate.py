"""Checks the files given to the retrieval:  python -m ingestion.validate [DIR]

Prints every problem (never a text) and exits with 1 if there is one. Needs no package and no database.
"""
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

from core import corpus

OUT = Path(__file__).resolve().parent / "out"
MAX_TEXT = 20000
TEXT = ("chunk_id", "source_id", "strategy", "locator", "text", "status", "content_hash")
OPTIONAL = {"title": str, "section": str, "lang": str, "version": str, "doc_type": str, "extraction": str, "modified": str, "superseded_by": str, "effective_from": str,
            "prev_chunk_id": str, "next_chunk_id": str, "position": int, "page": int, "n_tokens": int, "is_table": bool}
VALUES = {"status": {"published", "archived"}, "doc_type": {"pdf", "html", "scan", "image"}, "extraction": {"text", "ocr_tesseract", "vision"}}
TABLE = ("table_id", "source_id", "locator", "title", "status", "columns", "rows", "content_hash")
REPORT = {"source_id", "location", "kind", "length", "hash"}
KINDS = {"html_comment", "hidden_element", "white_text", "tiny_text", "script"}


def _read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def _is_date(value):
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)) and bool(datetime.date.fromisoformat(value))
    except ValueError:
        return False


def _source(row):
    try:
        return corpus.check(row["source_id"]) == row["source_id"]
    except corpus.NotInCorpus:
        return False


def _chunk(c, ids):
    missing = [f for f in TEXT if not isinstance(c.get(f), str) or not c[f].strip()]
    if missing:
        yield f"missing {', '.join(missing)}"
        return
    unknown = set(c) - set(TEXT) - set(OPTIONAL)
    if unknown:
        yield f"unknown field {', '.join(sorted(unknown))}"
    for name, kind in OPTIONAL.items():
        if c.get(name) is not None and type(c[name]) is not kind:
            yield f"{name} is not {kind.__name__}"
    for name, allowed in VALUES.items():
        if c.get(name) is not None and c[name] not in allowed:
            yield f"{name} is not one of {sorted(allowed)}"
    for name in ("modified", "effective_from"):
        if c.get(name) is not None and not _is_date(c[name]):
            yield f"{name} is not YYYY-MM-DD"
    if not _source(c):
        yield "source_id is not a document of the corpus"
    if len(c["text"]) > MAX_TEXT:
        yield f"text longer than {MAX_TEXT} characters"
    if hashlib.sha256(c["text"].encode("utf-8")).hexdigest() != c["content_hash"]:
        yield "content_hash is not the sha256 of text"
    for name in ("prev_chunk_id", "next_chunk_id"):
        if c.get(name) is not None and c[name] not in ids:
            yield f"{name} does not exist"


def _table(t, chunks):
    missing = [f for f in TABLE if not t.get(f)]
    if missing:
        yield f"missing {', '.join(missing)}"
        return
    if not _source(t):
        yield "source_id is not a document of the corpus"
    chunk = chunks.get(t["table_id"], {})
    if not chunk.get("is_table") or any(chunk.get(f) != t.get(f) for f in ("source_id", "locator", "page", "status")):
        yield "no table chunk with the same id, locator, page and status"
    if any(len(row) != len(t["columns"]) for row in t["rows"]):
        yield "rows and columns do not have the same length"


def problems(folder=OUT):
    folder, found = Path(folder), []
    try:
        chunks, tables, report = (_read(folder / name) for name in ("chunks.jsonl", "structured_tables.jsonl", "sanitization_report.jsonl"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return [f"not JSON lines in UTF-8 ({type(exc).__name__})"]
    if not chunks:
        return [f"no chunks.jsonl in {folder}"]
    by_id, seen = {c.get("chunk_id"): c for c in chunks}, set()
    for n, c in enumerate(chunks, 1):
        found += [f"chunks.jsonl:{n}: {p}" for p in _chunk(c, by_id)]
        if c.get("chunk_id") in seen:
            found.append(f"chunks.jsonl:{n}: duplicate chunk_id")
        seen.add(c.get("chunk_id"))
    if len({t.get("table_id") for t in tables}) != len(tables):
        found.append("structured_tables.jsonl: duplicate table_id")
    for n, t in enumerate(tables, 1):
        found += [f"structured_tables.jsonl:{n}: {p}" for p in _table(t, by_id)]
    for n, r in enumerate(report, 1):
        if set(r) != REPORT or r["kind"] not in KINDS:
            found.append(f"sanitization_report.jsonl:{n}: fields or kind not allowed")
    return found


if __name__ == "__main__":
    result = problems(sys.argv[1] if len(sys.argv) > 1 else OUT)
    print("\n".join(result) or "OK: every line respects the contract")
    sys.exit(bool(result))
