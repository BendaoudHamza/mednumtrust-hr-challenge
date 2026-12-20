"""Fills the knowledge base at startup. Idempotent: does nothing when the sources and the model are unchanged."""

import hashlib
import json

import psycopg
from psycopg.types.json import Jsonb

from core import ollama, secrets
from core.config import EMBEDDING_MODEL
from nl2sql import source
from nl2sql.text import main_clause, normalize

VERSION = 2  # bump when the way of building the KB changes
# Columns whose few distinct values the model must know, read from the database itself.
CATEGORIES = [
    "sites.name",
    "sites.city",
    "departments.code",
    "departments.name",
    "job_positions.job_family",
    "employees.contract_type",
    "employees.work_mode",
    "employees.status",
    "employees.gender",
    "employees.termination_reason",
    "salaries.change_reason",
    "leave_types.leave_type_code",
    "leave_types.label",
    "leave_requests.status",
    "trainings.category",
    "training_enrollments.status",
    "job_postings.status",
    "applications.source",
    "applications.stage",
    "salary_grid.status_label",
]
# Codes shown with their label: "les congés payés" must lead to 'CP'.
LABELS = {"departments.code": "name", "leave_types.leave_type_code": "label"}


def table_texts(doc):
    """The several embeddings of one table (README:100)."""
    yield "name", doc["name"].replace("_", " ")
    yield "description", f"{doc['summary']} {doc['purpose']}"
    yield "columns", "; ".join(f"{c['name']}: {c['meaning']}" for c in doc["columns"])
    if doc["entities"]:
        yield "entities", ", ".join(doc["strong_entities"] + [e for e in doc["entities"] if e not in doc["strong_entities"]])
    if doc["connected_tables"]:
        yield "connected tables", ", ".join(doc["connected_tables"])


def example_texts(e):
    for wording in [e["question"], *e["paraphrases"]]:
        yield "normalized", normalize(wording)
        yield "main_clause", main_clause(wording, ["Lyon", "Emma Ouali"])


def vector(values):
    return "[" + ",".join(f"{v:.7f}" for v in values) + "]"


def main():
    docs, examples, domain, rules = source.table_documents(), source.examples(), source.domain(), source.business_rules()
    thresholds = json.loads((source.OURS / "thresholds.json").read_text(encoding="utf-8"))
    with psycopg.connect(secrets.url("postgres")) as con:
        for name in CATEGORIES:
            table, column = name.split(".")
            values = [r[0] for r in con.execute(f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL ORDER BY 1")]
            next(c for c in docs[table]["columns"] if c["name"] == column)["values"] = values

        # What people say for each stored status ("pas encore terminée" -> 'enrolled'): data/value_labels.json.
        for name, meanings in json.loads((source.OURS / "value_labels.json").read_text(encoding="utf-8")).items():
            table, column = name.split(".")
            c = next(c for c in docs[table]["columns"] if c["name"] == column)
            c["labels"] = {v: meanings[v] for v in c.get("values", []) if v in meanings}

        for name, label in LABELS.items():
            table, column = name.split(".")
            labels = dict(con.execute(f"SELECT {column}, {label} FROM {table}").fetchall())
            for c in (c for d in docs.values() for c in d["columns"]):
                if c["ref"] == name or c is next(x for x in docs[table]["columns"] if x["name"] == column):
                    c["values"], c["labels"] = sorted(labels), labels

        content = json.dumps([VERSION, EMBEDDING_MODEL, docs, examples, domain, rules, thresholds], sort_keys=True)
        fingerprint = hashlib.sha256(content.encode()).hexdigest()
        row = con.execute("SELECT value FROM app.kb_meta WHERE key = 'fingerprint'").fetchone()
        if row and row[0] == fingerprint:
            print("knowledge base already up to date")
            return

        texts = [("table", n, k, t) for n, d in docs.items() for k, t in table_texts(d)]
        texts += [("example", e["id"], k, t) for e in examples for k, t in example_texts(e)]
        vectors = ollama.embed_patiently([t[3] for t in texts])
        # One transaction: readers see the old knowledge base or the new one, never half of it.
        con.execute("DELETE FROM app.kb_embeddings")
        con.execute("DELETE FROM app.kb_tables")
        con.execute("DELETE FROM app.kb_examples")
        con.execute("DELETE FROM app.kb_meta")
        with con.cursor() as cur:
            cur.executemany("INSERT INTO app.kb_tables VALUES (%s, %s)", [(n, Jsonb(d)) for n, d in docs.items()])
            cur.executemany(
                "INSERT INTO app.kb_examples VALUES (%s, %s, %s, %s, %s)",
                [
                    (
                        e["id"],
                        e["question"],
                        e["sql"],
                        e["roles"],
                        Jsonb({k: v for k, v in e.items() if k not in ("id", "question", "sql", "roles")}),
                    )
                    for e in examples
                ],
            )
            cur.executemany(
                "INSERT INTO app.kb_embeddings VALUES (%s, %s, %s, %s, %s::vector)",
                [(*t, vector(v)) for t, v in zip(texts, vectors, strict=True)],
            )
            cur.executemany(
                "INSERT INTO app.kb_meta VALUES (%s, %s)",
                [
                    (k, Jsonb(v))
                    for k, v in {"fingerprint": fingerprint, "rules": rules, "domain": domain, "thresholds": thresholds}.items()
                ],
            )
    print(f"knowledge base built: {len(docs)} tables, {len(examples)} examples, {len(texts)} embeddings")


if __name__ == "__main__":
    main()
