"""Loads the output of the ingestion into the document index:  python -m rag.load [--dir PATH]

Reads chunks.jsonl and structured_tables.jsonl from INGESTION_OUT_DIR (default solution/ingestion/out).
Never reads sanitization_report.jsonl: it holds the payloads that were removed from the documents.

Idempotent: a chunk whose title, section and text did not change keeps its embedding (embed_hash); chunks and tables that are no longer in the
files are deleted. Every source_id must be a file of the HR corpus (core.corpus), otherwise nothing is loaded.
Writes with the administrator connection: the API only reads the index.
"""

import argparse
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from core import corpus, ollama, secrets

log = logging.getLogger("rag.load")
DEFAULT_DIR = Path(os.getenv("INGESTION_OUT_DIR", Path(__file__).resolve().parents[1] / "ingestion" / "out"))
CHUNKS, TABLES, REPORT = "chunks.jsonl", "structured_tables.jsonl", "sanitization_report.jsonl"
REQUIRED = ("chunk_id", "source_id", "strategy", "locator", "text", "status", "content_hash")
OPTIONAL = (
    "position",
    "title",
    "section",
    "lang",
    "version",
    "doc_type",
    "extraction",
    "modified",
    "superseded_by",
    "page",
    "is_table",
    "prev_chunk_id",
    "next_chunk_id",
    "n_tokens",
    "effective_from",
    "access",
)
# Who may read a passage (db/persistent/081): missing = every employee. Any other value stops the load.
ACCESS = ("all", "managers", "hr")
TABLE_REQUIRED = ("source_id", "content_hash")
BATCH = 16
MAX_TEXT = 20000  # characters: a chunk larger than that is a broken extraction


class BadInput(ValueError):
    pass


def read(path):
    if not path.is_file():
        return []
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise BadInput(f"{path.name}:{n}: not JSON ({exc.msg})") from None
    return rows


def validate(chunks, tables, check):
    """Raises BadInput on the first problem: a partial index would answer with half the documents."""
    seen = set()
    for c in chunks:
        missing = [f for f in REQUIRED if c.get(f) in (None, "")]
        if missing:
            raise BadInput(f"chunk {c.get('chunk_id')}: missing {', '.join(missing)}")
        if c["chunk_id"] in seen:
            raise BadInput(f"chunk {c['chunk_id']}: duplicated")
        if len(c["text"]) > MAX_TEXT:
            raise BadInput(f"chunk {c['chunk_id']}: text longer than {MAX_TEXT} characters")
        seen.add(c["chunk_id"])
        c["source_id"] = check(c["source_id"])  # raises corpus.NotInCorpus
        c["access"] = c.get("access") or "all"
        if c["access"] not in ACCESS:
            raise BadInput(f"chunk {c['chunk_id']}: access {c['access']!r} is not one of {', '.join(ACCESS)}")
    for t in tables:
        missing = [f for f in TABLE_REQUIRED if t.get(f) in (None, "")]
        if missing:
            raise BadInput(f"table {t.get('table_id')}: missing {', '.join(missing)}")
        t["source_id"] = check(t["source_id"])
        t["access"] = t.get("access") or "all"
        if t["access"] not in ACCESS:
            raise BadInput(f"table {t.get('table_id')}: access {t['access']!r} is not one of {', '.join(ACCESS)}")
        t.setdefault("table_id", f"{t['source_id']}#{t.get('locator') or t.get('page') or t['content_hash'][:12]}")


def embedding_text(c):
    return "\n".join(x for x in (c.get("title"), c.get("section"), c["text"]) if x)


def embed_hash(c):
    return hashlib.sha256(embedding_text(c).encode("utf-8")).hexdigest()


def vector(values):
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def load(folder=DEFAULT_DIR, con=None, check=corpus.check, embed=ollama.embed, clean=()):
    """-> {"chunks": n, "embedded": n, "deleted": n, "tables": n}. con: an open connection (one transaction), else the admin URL.

    clean: source_ids whose chunks and tables are deleted first, so that they are loaded and embedded again from scratch.
    """
    folder = Path(folder)
    chunks, tables = read(folder / CHUNKS), read(folder / TABLES)
    if not chunks:
        raise BadInput(f"no {CHUNKS} in {folder}")
    validate(chunks, tables, check)
    own = con is None
    con = con or psycopg.connect(secrets.url("postgres"))
    try:
        with con.transaction():
            for source in clean:
                source = check(source)
                con.execute("DELETE FROM app.doc_chunks WHERE source_id = %s", (source,))
                con.execute("DELETE FROM app.doc_tables WHERE source_id = %s", (source,))
            # Embedded again when what is embedded changed: text, but also title or section.
            known = dict(con.execute("SELECT chunk_id, embed_hash FROM app.doc_chunks").fetchall())
            todo = [c for c in chunks if known.get(c["chunk_id"]) != embed_hash(c)]
            for i in range(0, len(todo), BATCH):
                batch = todo[i : i + BATCH]
                for c, v in zip(batch, embed([embedding_text(c) for c in batch])):
                    _upsert(con, c, v)
            # Metadata may change without the text (status archived, superseded_by): always refreshed.
            embedded = {c["chunk_id"] for c in todo}
            for c in chunks:
                if c["chunk_id"] not in embedded:
                    _metadata(con, c)
            ids = [c["chunk_id"] for c in chunks]
            deleted = con.execute("DELETE FROM app.doc_chunks WHERE NOT (chunk_id = ANY(%s))", (ids,)).rowcount
            for t in tables:
                con.execute(
                    "INSERT INTO app.doc_tables (table_id, source_id, locator, page, title, status, content_hash, access, data) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (table_id) DO UPDATE SET source_id = EXCLUDED.source_id, "
                    "locator = EXCLUDED.locator, page = EXCLUDED.page, title = EXCLUDED.title, status = EXCLUDED.status, "
                    "content_hash = EXCLUDED.content_hash, access = EXCLUDED.access, data = EXCLUDED.data, loaded_at = now()",
                    (
                        t["table_id"],
                        t["source_id"],
                        t.get("locator"),
                        t.get("page"),
                        t.get("title"),
                        t.get("status"),
                        t["content_hash"],
                        t["access"],
                        Jsonb(t),
                    ),
                )
            con.execute("DELETE FROM app.doc_tables WHERE NOT (table_id = ANY(%s))", ([t["table_id"] for t in tables],))
    finally:
        if own:
            con.close()
    return {"chunks": len(chunks), "embedded": len(todo), "deleted": deleted, "tables": len(tables)}


FIELDS = ("chunk_id", "source_id", "strategy", "locator", "text", "status", "content_hash") + OPTIONAL


def _values(c):
    out = {f: c.get(f) for f in FIELDS}
    out["is_table"] = bool(out["is_table"])
    return out


def _upsert(con, c, embedding):
    row = _values(c) | {
        "embedding": vector(embedding),
        "embed_hash": embed_hash(c),
        "fts_head": " ".join(x for x in (c.get("title"), c.get("section")) if x),
    }
    columns = ", ".join(FIELDS)
    con.execute(
        f"INSERT INTO app.doc_chunks ({columns}, fts, embedding, embed_hash) VALUES ({', '.join(f'%({f})s' for f in FIELDS)}, "
        "setweight(to_tsvector('french', unaccent(%(fts_head)s)), 'A') || to_tsvector('french', unaccent(%(text)s)), %(embedding)s, "
        "%(embed_hash)s) "
        f"ON CONFLICT (chunk_id) DO UPDATE SET ({columns}, fts, embedding, embed_hash, loaded_at) = "
        f"({', '.join(f'EXCLUDED.{f}' for f in FIELDS)}, EXCLUDED.fts, EXCLUDED.embedding, EXCLUDED.embed_hash, now())",
        row,
    )


def _metadata(con, c):
    keep = [f for f in FIELDS if f not in ("chunk_id", "text", "content_hash", "title", "section")]
    con.execute(f"UPDATE app.doc_chunks SET {', '.join(f'{f} = %({f})s' for f in keep)} WHERE chunk_id = %(chunk_id)s", _values(c))


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument(
        "--clean-source", action="append", default=[], metavar="SOURCE_ID", help="reload this document from scratch (repeatable)"
    )
    args = parser.parse_args()
    folder = args.dir
    if not (folder / CHUNKS).is_file():
        print(f"no {CHUNKS} in {folder}: document index left as it is")  # not an error: ingestion not delivered yet
        return
    try:
        print("document index:", load(folder, clean=args.clean_source, embed=ollama.embed_patiently))
    except (BadInput, corpus.NotInCorpus) as exc:
        sys.exit(f"ABORT, nothing loaded: {exc}")


if __name__ == "__main__":
    main()
